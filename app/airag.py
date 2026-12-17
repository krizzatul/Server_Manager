"""Întrebări pe documente (RAG): colecții de dosare indexate cu un model de embedding din Ollama.

O colecție = unul sau mai multe dosare din locațiile permise ale aplicației Fișiere. Panoul citește textul din
.pdf, .docx, .txt, .md, .csv, .rtf (simplu), îl taie în fragmente, calculează pentru fiecare un vector (embedding) și
îl păstrează în data/ai/rag/<id>/. La o întrebare, se caută cele mai apropiate fragmente și se dau modelului ca
context, cu sursa (fișier și pagină). Totul rămâne pe server.
"""
import json
import os
import re
import secrets
import threading
import time
import zipfile
from pathlib import Path

from . import ai, files
from .config import DATA_DIR

RAG_DIR = DATA_DIR / "ai" / "rag"
IMG_EXT = {".jpg", ".jpeg", ".png", ".tif", ".tiff", ".bmp"}
EXT = {".pdf", ".docx", ".txt", ".md", ".csv", ".rtf", ".html", ".htm"} | IMG_EXT
OCR_MAX_PAGES = 150       # pagini citite cu modelul de imagini pe fișier
OCR_PX = 1800
OCR_SHARE = 90            # cât din bara fișierului curent înseamnă citirea paginilor (restul: indexarea textului)             # latura mare a paginii trimise modelului
OCR_PROMPT = ("Transcrie fidel tot textul din această pagină scanată, în ordinea de citire. Păstrează diacriticele, "
              "numerele, datele, numerele cadastrale și de carte funciară exact cum apar. Tabelele le scrii rând cu rând, "
              "cu coloanele separate prin |. Nu adăuga comentarii, explicații sau rezumate. "
              "Dacă pagina nu conține text, răspunde doar: [fără text]")
MAX_FILE = 60 * 1024 * 1024
CHUNK, OVERLAP = 1200, 200
_jobs: dict = {}         # id colecție → stare indexare
_lock = threading.Lock()


def _np():
    try:
        import numpy as np
        return np
    except ImportError:
        raise RuntimeError("Lipsește biblioteca numpy (se instalează automat la actualizarea panoului; repornește panoul).")


# ------------------------------------------------------------------ colecții
def _cdir(cid: str) -> Path:
    if not re.fullmatch(r"[a-f0-9]{8}", cid or ""):
        raise RuntimeError("Colecție invalidă.")
    return RAG_DIR / cid


def _meta(cid: str) -> dict:
    return json.loads((_cdir(cid) / "meta.json").read_text(encoding="utf-8"))


def _save_meta(cid: str, m: dict):
    f = _cdir(cid) / "meta.json"
    tmp = f.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(m, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, f)


def _job_view(cid: str) -> dict:
    """Starea indexării pentru interfață, cu timpul pe pasul curent și încărcarea plăcii video (ca să se vadă că lucrează)."""
    j = {k: v for k, v in _jobs.get(cid, {}).items() if k != "cancel"}
    if j.get("running"):
        j["step_age"] = int(time.time() - j.get("step_start", time.time()))
        try:
            from . import gpu
            g = (gpu._state.get("gpus") or [None])[0]
            if g:
                j["gpu"] = {"util": g.get("utilization.gpu"), "temp": g.get("temperature.gpu"), "power": g.get("power.draw")}
        except Exception:  # noqa: BLE001
            pass
    return j


def _step(job: dict, stage: str, pct: float):
    job.update(stage=stage, pct=max(0, min(100, int(pct))), step_start=time.time())


def collections() -> list:
    out = []
    if RAG_DIR.exists():
        for d in sorted(RAG_DIR.iterdir()):
            try:
                m = json.loads((d / "meta.json").read_text(encoding="utf-8"))
            except Exception:
                continue
            m.pop("files", None)
            m["old_count"] = len(m.pop("old", None) or [])
            m["job"] = _job_view(m["id"])
            out.append(m)
    return out


def _check_folders(folders: list) -> list:
    out = []
    for f in folders or []:
        try:
            p = files.safe_path(str(f))
        except files.FileError as e:
            raise RuntimeError(f"{f}: {e}")
        if not p.is_dir():
            raise RuntimeError(f"{f} nu e un dosar.")
        from .config import BASE_DIR
        rp, panel = Path(os.path.realpath(p)), Path(os.path.realpath(BASE_DIR))
        if rp == panel or panel in rp.parents or rp in panel.parents:
            raise RuntimeError("Dosarul panoului conține parole și chei; nu poate fi indexat (nici un dosar care îl cuprinde).")
        out.append(str(p))
    if not out:
        raise RuntimeError("Alege cel puțin un dosar.")
    return out


_BAD_NAME = re.compile(r'[\x00-\x1f<>:"/\\|?*]')


def docs_root() -> Path:
    from .config import IS_WINDOWS
    c = ai.cfg()
    if c.get("docs_root"):
        return Path(c["docs_root"])
    if not IS_WINDOWS:
        return DATA_DIR / "ai" / "biblioteca"
    return Path(r"D:\AI\Documente") if os.path.isdir("D:\\") else Path(r"C:\ProgramData\ServerManager\ai-documente")


def _dirname(name: str) -> str:
    n = _BAD_NAME.sub("_", name).strip(" .")[:60] or "Documente"
    return n


def create(name: str, folders: list | None = None) -> dict:
    name = re.sub(r"[\x00-\x1f]", "", (name or "").strip())[:60] or "Documente"
    managed = not folders
    if managed:                                   # dosar propriu în biblioteca AI
        base = docs_root()
        target = base / _dirname(name)
        i = 2
        while target.exists():
            target = base / f"{_dirname(name)} ({i})"
            i += 1
        target.mkdir(parents=True)
        flist = [str(target)]
    else:
        flist = _check_folders(folders)
    cid = secrets.token_hex(4)
    d = RAG_DIR / cid
    d.mkdir(parents=True, exist_ok=True)
    m = {"id": cid, "name": name, "folders": flist, "managed": managed, "model": ai.cfg()["embed_model"], "created": int(time.time()),
         "indexed": None, "docs": 0, "chunks": 0, "skipped": 0, "files": {}}
    _save_meta(cid, m)
    return m


def update(cid: str, name: str | None, folders: list | None):
    m = _meta(cid)
    if name is not None:
        m["name"] = re.sub(r"[\x00-\x1f]", "", name.strip())[:60] or m["name"]
    if folders is not None:
        m["folders"] = _check_folders(folders)
    _save_meta(cid, m)


def delete(cid: str, with_files: bool = False):
    import shutil
    m = _meta(cid)
    if _jobs.get(cid, {}).get("running"):
        _jobs[cid]["cancel"] = True
        time.sleep(1)
    if with_files and m.get("managed"):          # doar dosarul creat de panou în biblioteca AI, niciodată dosare existente
        root = Path(m["folders"][0])
        if docs_root().resolve() in root.resolve().parents:
            shutil.rmtree(root, ignore_errors=True)
    shutil.rmtree(_cdir(cid), ignore_errors=True)
    _jobs.pop(cid, None)


# ------------------------------------------------------------------ extragere text
def _pdf(p: Path, ocr=None) -> list:
    try:
        from pypdf import PdfReader
    except ImportError:
        raise RuntimeError("lipsește biblioteca pypdf")
    out, empty = [], []
    pages = PdfReader(str(p)).pages
    for i, page in enumerate(pages, 1):
        try:
            t = page.extract_text() or ""
        except Exception:
            t = ""
        if len(t.strip()) >= 30:
            out.append((i, t))
        else:
            empty.append(i)
    if empty and ocr:
        out += ocr.pdf_pages(p, empty)
        out.sort(key=lambda x: x[0] or 0)
    return out


# ------------------------------------------------------------------ citire (OCR) cu un model care înțelege imagini
def ocr_prompt(model: str) -> str:
    """Modelele OCR dedicate (GLM-OCR) primesc comanda lor scurtă; cele generale, instrucțiunile complete."""
    return "Text Recognition:" if "glm-ocr" in (model or "").lower() else OCR_PROMPT


class OcrTransient(RuntimeError):
    """Citirea a eșuat din motive trecătoare: fișierul se reia la următoarea actualizare."""


class Ocr:
    """Citește paginile scanate cu un model vision din Ollama. Textul citit se păstrează în ocr/ al colecției,
    ca o reindexare (ex. alt model de embedding) să nu mai citească din nou paginile."""

    def __init__(self, model: str, cache_dir: Path, job: dict):
        self.model, self.cache, self.job = model, cache_dir, job
        self.partial, self.used = "", False
        cache_dir.mkdir(parents=True, exist_ok=True)

    def _key(self, p: Path) -> Path:
        import hashlib
        st = p.stat()
        return self.cache / (hashlib.sha256(f"{p}|{int(st.st_mtime)}|{st.st_size}|{self.model}".encode()).hexdigest()[:32] + ".json")

    def _read(self, jpeg: bytes) -> str:
        import base64
        d = ai.api("/api/chat", {"model": self.model, "stream": False, "keep_alive": ai.cfg()["keep_alive"],
                                 "options": {"temperature": 0, "num_ctx": 8192},
                                 "messages": [{"role": "user", "content": ocr_prompt(self.model), "images": [base64.b64encode(jpeg).decode()]}]},
                   timeout=900)
        t = (d.get("message") or {}).get("content") or ""
        t = re.sub(r"(?s)^\s*<think>.*?</think>", "", t).strip()
        return "" if t.strip("[] .").lower() == "fără text" else t

    @staticmethod
    def _jpeg(img) -> bytes:
        import io
        k = min(1.0, OCR_PX / max(img.size))
        if k < 1:
            img = img.resize((max(1, int(img.size[0] * k)), max(1, int(img.size[1] * k))))
        if img.mode not in ("RGB", "L"):
            from PIL import Image
            bg = Image.new("RGB", img.size, "white")
            bg.paste(img.convert("RGBA"), mask=img.convert("RGBA").split()[-1])
            img = bg
        buf = io.BytesIO()
        img.convert("RGB").save(buf, "JPEG", quality=88)
        return buf.getvalue()

    def _run(self, p: Path, pages: list, render) -> list:
        key = self._key(p)
        try:
            done = {int(k): v for k, v in json.loads(key.read_text(encoding="utf-8")).items()}
        except Exception:
            done = {}
        out = []
        if len(pages) > OCR_MAX_PAGES:
            self.partial = f"citite doar primele {OCR_MAX_PAGES} din {len(pages)} pagini scanate"
        pages = pages[:OCR_MAX_PAGES]
        for n, pg in enumerate(pages, 1):
            if self.job.get("cancel"):
                raise RuntimeError("Indexarea a fost oprită.")
            if pg not in done:
                _step(self.job, f"citire pagina {n} din {len(pages)} (model {self.model})", (n - 1) / len(pages) * OCR_SHARE)
                for attempt in range(3):     # erorile trecătoare (Ollama ocupat, model în încărcare) se reîncearcă
                    try:
                        done[pg] = self._read(self._jpeg(render(pg)))
                        self.job["preview"] = re.sub(r"\s+", " ", done[pg]).strip()[:220]
                        self.used = True
                        break
                    except RuntimeError as e:
                        if attempt == 2 or "oprită" in str(e):
                            raise OcrTransient(f"citirea paginii {pg} a eșuat: {e}")
                        time.sleep(5 * (attempt + 1))
                key.write_text(json.dumps(done, ensure_ascii=False), encoding="utf-8")
            if done[pg].strip():
                out.append((pg, done[pg]))
        return out

    def pdf_pages(self, p: Path, pages: list) -> list:
        try:
            import pypdfium2 as pdfium
        except ImportError:
            raise RuntimeError("lipsește biblioteca pypdfium2 (se instalează la actualizarea panoului)")
        doc = pdfium.PdfDocument(str(p))
        try:
            def render(pg):
                page = doc[pg - 1]
                w, h = page.get_size()
                return page.render(scale=max(0.5, min(4.0, OCR_PX / max(w, h, 1)))).to_pil()
            return self._run(p, pages, render)
        finally:
            doc.close()

    def image(self, p: Path) -> list:
        from PIL import Image, ImageSequence
        from itertools import islice
        Image.MAX_IMAGE_PIXELS = 200_000_000     # imagini scanate mari, dar nu „bombe” de pixeli
        with Image.open(p) as im:
            frames = [f.copy() for f in islice(ImageSequence.Iterator(im), OCR_MAX_PAGES)]
            self.total = getattr(im, "n_frames", len(frames))
        many = len(frames) > 1
        if self.total > len(frames):
            self.partial = f"citite doar primele {len(frames)} din {self.total} pagini"
        res = self._run(p, list(range(1, len(frames) + 1)), lambda pg: frames[pg - 1])
        return res if many else [(None, t) for _, t in res]


def ocr_model() -> str:
    """Modelul de citire setat, dacă e descărcat și înțelege imagini; altfel „”."""
    m = (ai.cfg().get("ocr_model") or "").strip()
    if not m:
        return ""
    names = [x.get("name") or x.get("model") for x in (ai.api("/api/tags").get("models") or [])]
    hit = next((n for n in names if n == m or (":" not in m and n.split(":")[0] == m)), None)
    if not hit or "vision" not in ai.caps(hit):
        return ""
    return hit


def _docx(p: Path) -> list:
    with zipfile.ZipFile(p) as z:
        xml = z.read("word/document.xml").decode("utf-8", "replace")
    paras = []
    for para in re.findall(r"<w:p[ >].*?</w:p>", xml, flags=re.S):
        t = "".join(re.findall(r"<w:t(?: [^>]*)?>([^<]*)</w:t>", para))
        if "<w:tab/>" in para:
            t = t.replace("\t", " ")
        paras.append(t)
    txt = "\n".join(paras)
    import html as h
    return [(None, h.unescape(txt))] if txt.strip() else []


def _plain(p: Path) -> list:
    raw = p.read_bytes()
    for enc in ("utf-8", "cp1250", "latin-1"):
        try:
            t = raw.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    if p.suffix.lower() in (".html", ".htm"):
        t = re.sub(r"(?s)<(script|style).*?</\1>", " ", t)
        t = re.sub(r"<[^>]+>", " ", t)
        import html as h
        t = h.unescape(t)
    if p.suffix.lower() == ".rtf":
        t = re.sub(r"\\[a-z]+-?\d* ?|[{}]", "", t)
    return [(None, t)] if t.strip() else []


def extract(p: Path, ocr=None) -> list:
    ext = p.suffix.lower()
    if ext == ".pdf":
        return _pdf(p, ocr)
    if ext in IMG_EXT:
        return ocr.image(p) if ocr else []
    if ext == ".docx":
        return _docx(p)
    return _plain(p)


def _chunks(pages: list) -> list:
    out = []
    for page, text in pages:
        t = re.sub(r"[ \t]+", " ", text)
        t = re.sub(r"\n{3,}", "\n\n", t).strip()
        i = 0
        while i < len(t):
            end = min(len(t), i + CHUNK)
            if end < len(t):                     # tăiem la sfârșit de frază/paragraf dacă se poate
                cut = max(t.rfind("\n", i + CHUNK // 2, end), t.rfind(". ", i + CHUNK // 2, end))
                if cut > i:
                    end = cut + 1
            piece = t[i:end].strip()
            if len(piece) > 40:
                out.append((page, piece))
            if end >= len(t):
                break
            i = max(end - OVERLAP, i + 1)
    return out


def _embed(model: str, texts: list) -> list:
    d = ai.api("/api/embed", {"model": model, "input": texts, "truncate": True}, timeout=600)
    return d.get("embeddings") or []


def _scan(m: dict) -> dict:
    """Fișierele colecției care pot fi indexate: cale → (mtime, mărime)."""
    found = {}
    for folder in m["folders"]:
        for root, dirs, fs in os.walk(folder):
            dirs[:] = [x for x in dirs if not x.startswith(("$", ".")) and x.lower() != "system volume information"]
            for f in fs:
                if f.startswith(("~$", "$")):
                    continue
                p = Path(root) / f
                if p.suffix.lower() in EXT:
                    try:
                        st = p.stat()
                    except OSError:
                        continue
                    if st.st_size <= MAX_FILE:
                        found[str(p)] = (int(st.st_mtime), st.st_size)
    return found


# ------------------------------------------------------------------ articole de lege (pentru citare)
_ART_HEAD = re.compile(r"(?:^|\n)[ \t]*(?:ARTICOLUL|Articolul|ART\.|Art\.)[ \t]*(\d+(?:\^\d+)?)(?=[ \t]*(?:[.\-–—:(]|\n|$))")
_ART_QUERY = re.compile(r"\bart(?:icolul|icolului|\.)?\s*(\d+(?:\^\d+)?)", re.I)


def _art_num(a: str) -> float:
    a = a.replace(" ", "")
    if "^" in a:
        x, y = a.split("^", 1)
        return int(x) + int(y) / 1000
    return float(int(a))


def _with_articles(pieces: list) -> list:
    """Pentru fiecare fragment (pagina, text) dintr-un fișier: (pagina, text, „art. 32” / „art. 32–34” / „”).
    Articolul curent se poartă de la un fragment la altul, deci și un fragment din mijlocul unui articol îl primește."""
    out, cur = [], None
    for page, text in pieces:
        heads = [(m.start(), m.group(1).replace(" ", "")) for m in _ART_HEAD.finditer(text)]
        arts = []
        if cur and (not heads or len(text[:heads[0][0]].strip()) > 40):
            arts.append(cur)
        arts += [h for _, h in heads]
        if heads:
            cur = heads[-1][1]
        label = "" if not arts else (f"art. {arts[0]}" if len(set(arts)) == 1 else f"art. {arts[0]}–{arts[-1]}")
        out.append((page, text, label))
    return out


def _art_range(label: str):
    nums = re.findall(r"\d+(?:\^\d+)?", label or "")
    if not nums:
        return None
    v = [_art_num(n) for n in nums]
    return min(v), max(v)


# ------------------------------------------------------------------ căutare după cuvinte (BM25), pentru căutarea hibridă
_STOP = set("si sau in la de pe cu din care ce este sunt a al ai ale un o unei unui prin pentru fie nu se sa ca mai iar "
            "lui lor cel cea cei cele acest aceasta acesta aceste acestor fost fi va vor poate pot dupa catre".split())


def _tokens(text: str) -> list:
    import unicodedata
    t = unicodedata.normalize("NFD", (text or "").lower().replace("ş", "s").replace("ţ", "t"))
    t = "".join(ch for ch in t if unicodedata.category(ch) != "Mn")
    out = []
    for w in re.findall(r"[a-z]+|\d+", t):
        if w.isdigit():
            out.append(w)
        elif len(w) > 2 and w not in _STOP:
            out.append(w[:7] if len(w) > 7 else w)   # „rădăcină” simplă: cadastrală/cadastrale → cadastr
    return out


class _Bm25:
    def __init__(self, texts: list, k1: float = 1.4, b: float = 0.75):
        import math
        from collections import Counter
        self.k1, self.b = k1, b
        docs = [Counter(_tokens(t)) for t in texts]
        self.len = [sum(d.values()) for d in docs]
        self.avg = (sum(self.len) / len(docs)) if docs else 1
        self.post: dict = {}
        for i, d in enumerate(docs):
            for w, n in d.items():
                self.post.setdefault(w, []).append((i, n))
        N = len(docs)
        self.idf = {w: math.log(1 + (N - len(p) + 0.5) / (len(p) + 0.5)) for w, p in self.post.items()}

    def scores(self, query: str) -> dict:
        out: dict = {}
        for w in set(_tokens(query)):
            for i, n in self.post.get(w, ()):
                denom = n + self.k1 * (1 - self.b + self.b * self.len[i] / (self.avg or 1))
                out[i] = out.get(i, 0.0) + self.idf[w] * n * (self.k1 + 1) / denom
        return out


# ------------------------------------------------------------------ indexare (incrementală: doar fișierele noi/modificate)
def index(cid: str, full: bool = False):
    if _jobs.get(cid, {}).get("running"):
        raise RuntimeError("Indexarea rulează deja.")
    m = _meta(cid)
    job = {"running": True, "done": 0, "total": 0, "file": "", "error": "", "cancel": False, "started": int(time.time())}
    _jobs[cid] = job

    def run():
        np = None
        try:
            np = _np()
            d = _cdir(cid)
            model = m.get("model") or ai.cfg()["embed_model"]
            if not ai.running():
                raise RuntimeError("Ollama nu rulează.")
            names = [x.get("name") or x.get("model") for x in (ai.api("/api/tags").get("models") or [])]
            if not any(n == model or n.split(":")[0] == model.split(":")[0] for n in names):
                raise RuntimeError(f"Modelul de embedding „{model}” nu e descărcat. Descarcă-l din tab-ul Modele.")
            om = ocr_model()
            ocr = Ocr(om, d / "ocr", job) if om else None
            found = _scan(m)
            old_files = {} if full else m.get("files", {})
            # fișierele sărite pentru că nu aveam model de citire se reiau când există unul
            todo = [f for f in found if full or f not in old_files or tuple(old_files[f]["sig"]) != found[f]
                    or (ocr and old_files[f].get("retry"))]
            todo_set = set(todo)
            # păstrăm fragmentele fișierelor neschimbate
            keep_chunks, keep_vecs = [], []
            if not full and (d / "chunks.jsonl").exists() and (d / "vectors.npy").exists():
                vecs = np.load(d / "vectors.npy")
                with open(d / "chunks.jsonl", encoding="utf-8") as fh:
                    for i, line in enumerate(fh):
                        c = json.loads(line)
                        if c["f"] in found and c["f"] in old_files and c["f"] not in todo_set and i < len(vecs):
                            keep_chunks.append(c)
                            keep_vecs.append(vecs[i])
            job["total"] = len(todo)
            new_files = {f: old_files[f] for f in found if f in old_files and f not in todo_set}
            new_chunks, new_vecs, skipped = [], [], 0
            for f in todo:
                if job["cancel"]:
                    raise RuntimeError("Indexarea a fost oprită.")
                job["file"] = os.path.basename(f)
                job.pop("preview", None)
                _step(job, "extrag textul", 0)
                retry = False
                if ocr:
                    ocr.partial, ocr.used = "", False
                try:
                    pieces = _chunks(extract(Path(f), ocr))
                except OcrTransient as e:
                    pieces, err, retry = [], str(e)[:160] + " (se reia la următoarea actualizare)", True
                except RuntimeError as e:
                    if "oprită" in str(e):
                        raise
                    pieces, err = [], str(e)[:160]
                except Exception as e:  # noqa: BLE001
                    pieces, err = [], str(e)[:160]
                else:
                    err = ""
                    if not pieces:
                        if ocr:
                            err = "fără text, nici după citirea paginilor"
                        else:
                            retry = True
                            err = "scanat sau imagine (fără text); se citește automat după ce descarci modelul de imagini " + (ai.cfg().get("ocr_model") or "") \
                                if (ai.cfg().get("ocr_model") or "") else "scanat (fără text); citirea paginilor e oprită din Setări"
                if not pieces:
                    skipped += 1
                    new_files[f] = {"sig": list(found[f]), "chunks": 0, "note": err, **({"retry": True} if retry else {})}
                    job["done"] += 1
                    continue
                base = OCR_SHARE if (ocr and ocr.used) else 0
                pieces = _with_articles(pieces)
                for b in range(0, len(pieces), 32):
                    _step(job, f"indexez textul: fragmentele {b + 1}–{min(b + 32, len(pieces))} din {len(pieces)} (model {model})",
                          base + (100 - base) * b / len(pieces))
                    batch = pieces[b:b + 32]
                    embs = _embed(model, [t for _, t, _a in batch])
                    for (page, text, art), e in zip(batch, embs):
                        v = np.asarray(e, dtype=np.float32)
                        n = np.linalg.norm(v)
                        new_vecs.append(v / n if n else v)
                        new_chunks.append({"f": f, "p": page, "t": text, **({"a": art} if art else {})})
                new_files[f] = {"sig": list(found[f]), "chunks": len(pieces), **({"note": "parțial: " + ocr.partial} if ocr and ocr.partial else {})}
                job["done"] += 1
            all_chunks = keep_chunks + new_chunks
            all_vecs = keep_vecs + new_vecs
            with _lock:
                # scriem întâi fișiere temporare, apoi le înlocuim; o oprire în mijloc lasă indexul vechi întreg
                with open(d / "chunks.jsonl.tmp", "w", encoding="utf-8") as fh:
                    for c in all_chunks:
                        fh.write(json.dumps(c, ensure_ascii=False) + "\n")
                if all_vecs:
                    with open(d / "vectors.npy.tmp", "wb") as fh:
                        np.save(fh, np.vstack(all_vecs).astype(np.float32))
                    os.replace(d / "vectors.npy.tmp", d / "vectors.npy")
                elif (d / "vectors.npy").exists():
                    (d / "vectors.npy").unlink()
                os.replace(d / "chunks.jsonl.tmp", d / "chunks.jsonl")
                m.update(files=new_files, indexed=int(time.time()), docs=sum(1 for x in new_files.values() if x.get("chunks")),
                         chunks=len(all_chunks), skipped=sum(1 for x in new_files.values() if not x.get("chunks")), model=model)
                _save_meta(cid, m)
            _cache.pop(cid, None)
        except Exception as e:  # noqa: BLE001
            job["error"] = str(e)[:300]
        finally:
            job["running"] = False
            job["file"] = ""
            job.pop("stage", None); job.pop("preview", None)
    threading.Thread(target=run, daemon=True, name=f"rag-{cid}").start()


def cancel(cid: str):
    if cid in _jobs:
        _jobs[cid]["cancel"] = True


def skipped_files(cid: str) -> list:
    m = _meta(cid)
    return [{"file": f, "note": x.get("note", "")} for f, x in m.get("files", {}).items() if not x.get("chunks")][:500]


# ------------------------------------------------------------------ căutare
_cache: dict = {}


def _load(cid: str):
    np = _np()
    d = _cdir(cid)
    c = _cache.get(cid)
    mt = (d / "vectors.npy").stat().st_mtime if (d / "vectors.npy").exists() else 0
    if c and c[0] == mt:
        return c[1], c[2]
    if not mt:
        return None, []
    with _lock:   # nu citim în timp ce indexarea înlocuiește fișierele
        vecs = np.load(d / "vectors.npy")
        with open(d / "chunks.jsonl", encoding="utf-8") as fh:
            chunks = [json.loads(line) for line in fh]
    if len(vecs) != len(chunks):    # index nepotrivit (oprire în timpul scrierii): mai bine nimic decât surse greșite
        raise RuntimeError("Indexul colecției e incomplet. Apasă „Reindexează tot”.")
    _cache[cid] = (mt, vecs, chunks)
    _bm25.pop(cid, None)
    return vecs, chunks


_bm25: dict = {}
RRF_K = 60


def search(cid: str, query: str, k: int = 6, include_old: bool = False) -> list:
    """Căutare hibridă: după sens (vectori) și după cuvinte (BM25), combinate prin rang (RRF).
    Cuvintele exacte (numere de articole, „HG 1112”, numere cadastrale) nu se mai pierd printre fragmente „asemănătoare”.
    Dacă întrebarea pomenește „art. 32”, fragmentele din articolul 32 urcă în față. Versiunile vechi sunt excluse."""
    np = _np()
    m = _meta(cid)
    vecs, chunks = _load(cid)
    if vecs is None or not len(chunks):
        raise RuntimeError("Colecția nu e indexată încă.")
    old = set(m.get("old") or []) if not include_old else set()
    allowed = np.array([c["f"] not in old for c in chunks], dtype=bool)
    if not allowed.any():
        raise RuntimeError("Toate documentele colecției sunt marcate ca versiuni vechi.")
    q = np.asarray(_embed(m.get("model") or ai.cfg()["embed_model"], [query])[0], dtype=np.float32)
    q /= (np.linalg.norm(q) or 1)
    vs = vecs @ q
    vs_masked = np.where(allowed, vs, -np.inf)
    deep = max(50, k * 8)
    vec_rank = [int(i) for i in np.argsort(-vs_masked)[:deep] if allowed[int(i)]]
    if cid not in _bm25:
        _bm25[cid] = _Bm25([c["t"] for c in chunks])
    bs = _bm25[cid].scores(query)
    kw_rank = [i for i, _ in sorted(((i, v) for i, v in bs.items() if allowed[i]), key=lambda x: -x[1])[:deep]]
    fused: dict = {}
    for rank_list in (vec_rank, kw_rank):
        for r, i in enumerate(rank_list):
            fused[i] = fused.get(i, 0.0) + 1.0 / (RRF_K + r + 1)
    # articole cerute explicit în întrebare
    want = [_art_num(a) for a in _ART_QUERY.findall(query or "")]
    if want:
        for i, c in enumerate(chunks):
            rng = _art_range(c.get("a", ""))
            if allowed[i] and rng and any(rng[0] <= w <= rng[1] for w in want):
                fused[i] = fused.get(i, 0.0) + 2.0 / RRF_K
    out, seen = [], set()
    for i in sorted(fused, key=lambda x: -fused[x]):
        c = chunks[i]
        key = (c["f"], c["p"], c["t"])         # doar fragmentele identice sunt dubluri (nu cele care încep la fel)
        if key in seen:
            continue
        seen.add(key)
        out.append({"file": c["f"], "name": os.path.basename(c["f"]), "page": c["p"], "article": c.get("a", ""),
                    "text": c["t"], "score": round(float(vs[i]), 3), "kw": round(float(bs.get(i, 0.0)), 2)})
        if len(out) >= k:
            break
    return out


def context_prompt(sources: list) -> str:
    parts = [f"[{i}] {s['name']}{f', pagina {s['page']}' if s['page'] else ''}{f', {s['article']}' if s.get('article') else ''}:\n{s['text']}"
             for i, s in enumerate(sources, 1)]
    return ("Răspunde la întrebarea utilizatorului folosind în primul rând fragmentele de mai jos din documentele lui. "
            "Citează sursele cu numărul lor între paranteze drepte, de ex. [1] sau [2][3]. Când fragmentul e dintr-un act normativ "
            "și are articolul indicat, pomenește și articolul (de ex. „conform art. 32 [2]”). "
            "Dacă fragmentele nu conțin răspunsul, spune clar că nu l-ai găsit în documente și abia apoi, separat, ce știi tu în general. "
            "Răspunde în limba în care e pusă întrebarea.\n\n--- FRAGMENTE ---\n" + "\n\n".join(parts))



# ------------------------------------------------------------------ fișierele unei colecții (răsfoire, încărcare, dosare, ștergere)
MAX_UPLOAD = 200 * 1024 * 1024


def _place(cid: str, folder_idx: int, rel: str) -> tuple:
    m = _meta(cid)
    try:
        root = Path(m["folders"][int(folder_idx)])
    except (IndexError, ValueError):
        raise RuntimeError("Dosar invalid.")
    parts = [p for p in (rel or "").replace("\\", "/").split("/") if p]
    if any(p in (".", "..") or _BAD_NAME.search(p) for p in parts):
        raise RuntimeError("Cale invalidă.")
    p = root.joinpath(*parts)
    if not (p.resolve() == root.resolve() or root.resolve() in p.resolve().parents):
        raise RuntimeError("Cale invalidă.")
    return m, root, p, parts


def list_files(cid: str, folder_idx: int = 0, rel: str = "") -> dict:
    m, root, p, parts = _place(cid, folder_idx, rel)
    if not p.is_dir():
        raise RuntimeError("Dosarul nu există.")
    info = m.get("files", {})
    old = set(m.get("old") or [])
    items = []
    for e in sorted(p.iterdir(), key=lambda x: (not x.is_dir(), x.name.lower())):
        if e.name.startswith(("$", "~$")) or e.name.lower() == "system volume information":
            continue
        try:
            st = e.stat()
        except OSError:
            continue
        it = {"name": e.name, "dir": e.is_dir(), "size": None if e.is_dir() else st.st_size, "mtime": int(st.st_mtime),
              **({"old": True} if str(e) in old else {})}
        if not e.is_dir():
            f = info.get(str(e))
            if e.suffix.lower() not in EXT:
                it["status"] = "ignored"
            elif not f or tuple(f["sig"]) != (int(st.st_mtime), st.st_size):
                it["status"] = "pending"
            elif f.get("chunks"):
                it["status"], it["chunks"] = "ok", f["chunks"]
            else:
                it["status"], it["note"] = "skipped", f.get("note", "")
        items.append(it)
    return {"folders": m["folders"], "folder": int(folder_idx), "path": "/".join(parts), "items": items[:3000],
            "managed": bool(m.get("managed")), "ext": sorted(EXT)}


def make_dir(cid: str, folder_idx: int, rel: str, name: str) -> str:
    _, _, p, _ = _place(cid, folder_idx, rel)
    name = (name or "").strip()
    if not name or _BAD_NAME.search(name) or name in (".", ".."):
        raise RuntimeError("Nume de dosar invalid.")
    (p / name).mkdir(exist_ok=False)
    return str(p / name)


def upload(cid: str, folder_idx: int, rel: str, filename: str, src) -> str:
    _, _, p, _ = _place(cid, folder_idx, rel)
    name = Path(filename or "fisier").name
    if _BAD_NAME.search(name):
        name = _BAD_NAME.sub("_", name)
    if Path(name).suffix.lower() not in EXT:
        raise RuntimeError(f"{name}: tip de fișier necunoscut pentru AI (se acceptă {', '.join(sorted(EXT))}).")
    target = p / name
    i = 1
    while target.exists():
        target = p / f"{Path(name).stem} ({i}){Path(name).suffix}"
        i += 1
    n = 0
    with open(target, "wb") as out:
        while True:
            b = src.read(1 << 20)
            if not b:
                break
            n += len(b)
            if n > MAX_UPLOAD:
                out.close()
                target.unlink(missing_ok=True)
                raise RuntimeError(f"{name}: mai mare de {MAX_UPLOAD // 1048576} MB.")
            out.write(b)
    return str(target)


def delete_path(cid: str, folder_idx: int, rel: str) -> str:
    import shutil
    m, root, p, parts = _place(cid, folder_idx, rel)
    if not parts:
        raise RuntimeError("Nu șterg dosarul principal al colecției.")
    if not m.get("managed"):
        raise RuntimeError("Fișierele din dosarele existente se șterg din aplicația Fișiere, nu de aici.")
    if p.is_dir():
        shutil.rmtree(p)
    elif p.exists():
        p.unlink()
    return str(p)


# ------------------------------------------------------------------ versiuni: un document înlocuit rămâne, dar nu mai e folosit la răspunsuri
def set_old(cid: str, folder_idx: int, rel: str, old: bool) -> bool:
    with _lock:
        m, root, p, parts = _place(cid, folder_idx, rel)
        if not p.is_file():
            raise RuntimeError("Fișierul nu există.")
        lst = [x for x in (m.get("old") or []) if x != str(p)]
        if old:
            lst.append(str(p))
        m["old"] = lst
        _save_meta(cid, m)
    return old


# ------------------------------------------------------------------ indexare automată: fișierele puse în dosare (și prin rețea)
AUTO_EVERY = 300      # secunde între verificări
AUTO_SETTLE = 120     # un fișier e luat abia când n-a mai fost modificat de atâtea secunde (copiere terminată)
_auto = {"started": False, "last": {}}


def pending_changes(cid: str) -> int:
    """Câte fișiere sunt noi, modificate sau dispărute față de index (doar cele „așezate”)."""
    m = _meta(cid)
    found = _scan(m)
    files = m.get("files", {})
    now = time.time()
    changed = [f for f, sig in found.items() if (f not in files or tuple(files[f]["sig"]) != sig) and now - sig[0] > AUTO_SETTLE]
    gone = [f for f in files if f not in found]
    return len(changed) + len(gone)


def _auto_loop():
    import logging
    log = logging.getLogger("servermanager")
    while True:
        time.sleep(AUTO_EVERY)
        try:
            if not ai.running():
                continue
            for c in collections():
                cid = c["id"]
                if c.get("auto") is False or _jobs.get(cid, {}).get("running") or not c.get("indexed"):
                    continue
                n = pending_changes(cid)
                if n:
                    log.info("indexare automată %s: %d fișiere schimbate", c.get("name"), n)
                    _auto["last"][cid] = int(time.time())
                    index(cid)
        except Exception as e:  # noqa: BLE001
            log.warning("indexare automată: %s", e)


def start_auto():
    if not _auto["started"]:
        _auto["started"] = True
        threading.Thread(target=_auto_loop, daemon=True, name="rag-auto").start()


def set_auto(cid: str, on: bool):
    with _lock:
        m = _meta(cid)
        m["auto"] = bool(on)
        _save_meta(cid, m)
