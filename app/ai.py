"""Secțiunea AI: Ollama pe server (instalare, serviciu, modele), chat din panou și acces din rețeaua locală cu chei API.

Siguranță:
- Ollama ascultă DOAR pe 127.0.0.1:11434 (nu are autentificare proprie); din afară se ajunge la el numai prin panou.
- Instalarea folosește arhiva oficială de pe GitHub (ollama/ollama), verificată cu suma SHA-256 publicată la release.
- Accesul din rețea trece prin panou (/ai/v1, compatibil OpenAI, și /ai/api, nativ Ollama), doar de pe adrese din
  rețeaua locală, cu cheie API; se permit doar operațiile de folosire (chat, completări, embedding, listă modele),
  niciodată descărcare, ștergere sau creare de modele.
"""
import hashlib
import ipaddress
import json
import os
import re
import secrets
import shutil
import threading
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

from .config import CONFIG, DATA_DIR, IS_WINDOWS, save_config

AI_DIR = DATA_DIR / "ai"
CHATS_DIR = AI_DIR / "chats"
OLLAMA = "http://127.0.0.1:11434"
TASK = "ServerManager-Ollama"
GH_LATEST = "https://api.github.com/repos/ollama/ollama/releases/latest"
ASSET = "ollama-windows-amd64.zip"
UA = "ServerManager (+https://github.com/krizzatul/Server_Manager)"
_MODEL_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._\-/:]{0,199}$")

# modele potrivite pentru o placă de 16 GB (Tesla T4); utilizatorul poate scrie oricare alt nume din ollama.com/library
SUGGEST = [
    {"name": "qwen3.5:9b", "size": "~6 GB", "desc": "Generația nouă Qwen: asistent general, bun în română, cu unelte și gândire; intră complet pe T4."},
    {"name": "qwen3:8b", "size": "5,2 GB", "desc": "General, foarte bun în română, gândește înainte să răspundă; rapid pe T4."},
    {"name": "qwen3:14b", "size": "9,3 GB", "desc": "Mai deștept decât 8b, încă intră complet în cei 16 GB; mai lent."},
    {"name": "gemma3:12b", "size": "8,1 GB", "desc": "Model Google, bun la texte și rezumate; înțelege și imagini."},
    {"name": "llama3.1:8b", "size": "4,9 GB", "desc": "Model Meta, general, rapid."},
    {"name": "qwen2.5-coder:14b", "size": "9,0 GB", "desc": "Specializat pe programare (Python, AutoLISP, PowerShell)."},
    {"name": "deepseek-r1:14b", "size": "9,0 GB", "desc": "Raționament pas cu pas (matematică, logică); răspunde mai lent."},
    {"name": "bge-m3", "size": "1,2 GB", "desc": "Model de embedding (multilingv, bun în română) pentru întrebări pe documente.", "embed": True},
    {"name": "glm-ocr", "size": "2,2 GB", "desc": "Model mic dedicat citirii documentelor scanate (text, tabele); bun ca „model pentru citirea scanărilor”.", "vision": True},
    {"name": "qwen3-vl:8b", "size": "6,1 GB", "desc": "Înțelege imagini: poze, planuri scanate, schițe, capturi; citește text din imagini.", "vision": True},
    {"name": "qwen3-embedding:4b", "size": "2,5 GB", "desc": "Embedding de calitate mai mare, multilingv (și română); căutare mai precisă în documente.", "embed": True},
]


def cfg() -> dict:
    c = {"install_dir": r"C:\Program Files\Ollama", "models_dir": "", "keep_alive": "30m", "lan": False, "keys": [],
         "embed_model": "bge-m3", "ocr_model": "qwen3-vl:8b", "default_model": "", "context": 8192, "debug": False}
    c.update(CONFIG.get("ai", {}))
    if not c["models_dir"]:
        c["models_dir"] = r"D:\AI\ollama\models" if (not IS_WINDOWS or os.path.isdir("D:\\")) else r"C:\ProgramData\ServerManager\ollama\models"
    return c


def _save(c: dict):
    CONFIG["ai"] = c
    save_config(CONFIG)


def public_cfg() -> dict:
    c = cfg()
    return {k: v for k, v in c.items() if k != "keys"} | {
        "keys": [{k: x.get(k) for k in ("id", "name", "prefix", "created", "last_used", "uses", "last_ip")} for x in c["keys"]]}


# ================================================================== comunicare cu Ollama
def _req(path: str, data=None, method=None, timeout=20):
    body = json.dumps(data).encode() if data is not None else None
    r = urllib.request.Request(OLLAMA + path, data=body, method=method or ("POST" if body is not None else "GET"),
                               headers={"Content-Type": "application/json"})
    return urllib.request.urlopen(r, timeout=timeout)


def api(path: str, data=None, method=None, timeout=20):
    try:
        with _req(path, data, method, timeout) as r:
            raw = r.read()
            return json.loads(raw) if raw else {}
    except urllib.error.HTTPError as e:
        try:
            msg = json.loads(e.read()).get("error") or str(e)
        except Exception:
            msg = str(e)
        raise RuntimeError(f"Ollama: {msg}")
    except (urllib.error.URLError, OSError):
        raise RuntimeError("Ollama nu rulează (sau nu e instalat).")


def running() -> bool:
    try:
        api("/api/version", timeout=3)
        return True
    except RuntimeError:
        return False


def _exe() -> Path:
    return Path(cfg()["install_dir"]) / "ollama.exe"


def _ps(script: str, env: dict | None = None, timeout=120):
    from .winops import ps
    return ps(script, env, timeout=timeout)


def status() -> dict:
    c = cfg()
    st = {"windows": IS_WINDOWS, "installed": _exe().exists() if IS_WINDOWS else running(), "running": False, "version": "",
          "task": False, "models_dir": c["models_dir"], "install_dir": c["install_dir"], "loaded": [], "install": dict(_install),
          "free": None, "lan": c["lan"], "keep_alive": c["keep_alive"], "embed_model": c["embed_model"], "ocr_model": c.get("ocr_model", ""),
          "default_model": c["default_model"], "context": c["context"]}
    try:
        st["version"] = api("/api/version", timeout=3).get("version", "")
        st["running"] = True
        st["loaded"] = api("/api/ps", timeout=5).get("models") or []
    except RuntimeError:
        pass
    try:
        p = Path(c["models_dir"])
        while not p.exists() and p.parent != p:
            p = p.parent
        st["free"] = shutil.disk_usage(p).free
    except Exception:
        pass
    st.update(compute_info())
    st.update(driver=driver_version(), driver_ok=driver_ok(), auto_restart=_watch["last"])
    if IS_WINDOWS:
        try:
            st["task"] = bool(_ps(f"[bool](Get-ScheduledTask -TaskName '{TASK}' -ErrorAction SilentlyContinue)", timeout=30))
        except Exception:
            pass
    return st


# ================================================================== instalare / actualizare / serviciu
_install = {"running": False, "phase": "", "done": 0, "total": 0, "error": "", "version": "", "msg": ""}


def _gh_json(url):
    r = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(r, timeout=30) as f:
        return json.loads(f.read())


def _expected_sha(rel: dict, asset: dict) -> str:
    d = (asset.get("digest") or "").lower()
    if d.startswith("sha256:"):
        return d.split(":", 1)[1]
    sums = next((a for a in rel.get("assets", []) if a["name"] in ("sha256sum.txt", "sha256sums.txt")), None)
    if sums:
        r = urllib.request.Request(sums["browser_download_url"], headers={"User-Agent": UA})
        with urllib.request.urlopen(r, timeout=30) as f:
            for line in f.read().decode("utf-8", "replace").splitlines():
                parts = line.split()
                if len(parts) >= 2 and parts[-1].lstrip("*./") == ASSET:
                    return parts[0].lower()
    return ""


def _serve_cmd() -> Path:
    c = cfg()
    AI_DIR.mkdir(parents=True, exist_ok=True)
    p = AI_DIR / "ollama-serve.cmd"
    Path(c["models_dir"]).mkdir(parents=True, exist_ok=True)
    p.write_text("\r\n".join([
        "@echo off",
        "rem Generat de Server Manager. Ollama ascultă doar local; accesul din rețea trece prin panou.",
        "set OLLAMA_HOST=127.0.0.1:11434",
        f"set OLLAMA_MODELS={c['models_dir']}",
        f"set OLLAMA_KEEP_ALIVE={c['keep_alive']}",
        f"set OLLAMA_CONTEXT_LENGTH={int(c['context'])}",
        f"set OLLAMA_DEBUG={'1' if c.get('debug') else '0'}",
        f"\"{_exe()}\" serve >> \"{AI_DIR / 'ollama.log'}\" 2>&1",
    ]) + "\r\n", encoding="utf-8")
    return p


def register_task():
    cmd = _serve_cmd()
    _ps("$a = New-ScheduledTaskAction -Execute 'cmd.exe' -Argument ('/c \"' + $env:SM_CMD + '\"'); "
        "$t = New-ScheduledTaskTrigger -AtStartup; $t.Delay = 'PT90S'; "   # driverul plăcii video să fie gata
        "$p = New-ScheduledTaskPrincipal -UserId 'SYSTEM' -LogonType ServiceAccount -RunLevel Highest; "
        "$s = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries "
        "-ExecutionTimeLimit ([TimeSpan]::Zero) -RestartCount 999 -RestartInterval (New-TimeSpan -Minutes 1); "
        f"Register-ScheduledTask -TaskName '{TASK}' -Action $a -Trigger $t -Principal $p -Settings $s -Force "
        "-Description 'Ollama (modele AI locale), pornit de Server Manager' | Out-Null", {"CMD": str(cmd)})


def start_service():
    if not IS_WINDOWS:
        raise RuntimeError("Funcționează doar pe Windows.")
    log = AI_DIR / "ollama.log"
    try:
        if log.exists() and log.stat().st_size > 20 * 1024 * 1024:
            log.replace(AI_DIR / "ollama.log.1")
    except OSError:
        pass
    if not _exe().exists():
        raise RuntimeError("Ollama nu e instalat.")
    register_task()
    _ps(f"Start-ScheduledTask -TaskName '{TASK}'")
    for _ in range(30):
        if running():
            return
        time.sleep(1)
    raise RuntimeError("Ollama nu a pornit în 30 de secunde. Vezi data\\ai\\ollama.log.")


def stop_service():
    if not IS_WINDOWS:
        return
    _ps(f"Stop-ScheduledTask -TaskName '{TASK}' -ErrorAction SilentlyContinue; "
        "Get-Process ollama, 'ollama app' -ErrorAction SilentlyContinue | Where-Object { $_.Path -like ($env:SM_DIR + '*') } | Stop-Process -Force",
        {"DIR": cfg()["install_dir"]})
    for _ in range(15):
        if not running():
            return
        time.sleep(1)


def install(user: str) -> dict:
    if not IS_WINDOWS:
        raise RuntimeError("Funcționează doar pe Windows.")
    if _install["running"]:
        raise RuntimeError("Instalarea rulează deja.")
    _install.update(running=True, phase="check", done=0, total=0, error="", msg="")

    def run():
        tmp = AI_DIR / "tmp"
        try:
            rel = _gh_json(GH_LATEST)
            asset = next((a for a in rel.get("assets", []) if a["name"] == ASSET), None)
            if not asset:
                raise RuntimeError(f"Release-ul {rel.get('tag_name')} nu conține {ASSET}.")
            want = _expected_sha(rel, asset)
            if not want:
                raise RuntimeError("GitHub nu a publicat suma SHA-256 pentru arhivă; nu instalez un fișier neverificat.")
            _install.update(version=rel.get("tag_name", ""), phase="download", total=int(asset.get("size") or 0))
            tmp.mkdir(parents=True, exist_ok=True)
            z = tmp / ASSET
            h = hashlib.sha256()
            r = urllib.request.Request(asset["browser_download_url"], headers={"User-Agent": UA})
            with urllib.request.urlopen(r, timeout=60) as f, open(z, "wb") as out:
                while True:
                    b = f.read(1 << 20)
                    if not b:
                        break
                    out.write(b)
                    h.update(b)
                    _install["done"] += len(b)
            if h.hexdigest().lower() != want:
                raise RuntimeError("Suma SHA-256 a arhivei descărcate nu se potrivește cu cea publicată. Instalarea a fost oprită.")
            _install["phase"] = "extract"
            dest = Path(cfg()["install_dir"])
            new = dest.with_name(dest.name + ".nou")
            shutil.rmtree(new, ignore_errors=True)
            with zipfile.ZipFile(z) as zf:
                for m in zf.infolist():          # protecție la căi de tip „..\”
                    target = (new / m.filename).resolve()
                    if not str(target).startswith(str(new.resolve())):
                        raise RuntimeError("Arhivă cu căi invalide.")
                zf.extractall(new)
            _install["phase"] = "service"
            was = running()
            stop_service()
            old = dest.with_name(dest.name + ".vechi")
            shutil.rmtree(old, ignore_errors=True)
            if dest.exists():
                dest.rename(old)
            new.rename(dest)
            shutil.rmtree(old, ignore_errors=True)
            start_service()
            _install.update(phase="done", msg=f"Ollama {rel.get('tag_name')} instalat și pornit." + ("" if was else ""))
        except Exception as e:  # noqa: BLE001
            _install.update(phase="error", error=str(e)[:400])
        finally:
            _install["running"] = False
            shutil.rmtree(tmp, ignore_errors=True)
    threading.Thread(target=run, daemon=True, name="ollama-install").start()
    return dict(_install)


def uninstall():
    stop_service()
    _ps(f"Unregister-ScheduledTask -TaskName '{TASK}' -Confirm:$false -ErrorAction SilentlyContinue")
    shutil.rmtree(cfg()["install_dir"], ignore_errors=True)


def set_settings(d: dict) -> list:
    c = cfg()
    changed = []
    if "keep_alive" in d:
        v = str(d["keep_alive"]).strip()
        if not re.fullmatch(r"-1|0|\d{1,4}[smh]", v):
            raise RuntimeError("Timp de păstrare invalid (ex. 5m, 30m, 2h, -1 = mereu).")
        c["keep_alive"] = v; changed.append("keep_alive")
    if "context" in d:
        c["context"] = max(2048, min(131072, int(d["context"]))); changed.append("context")
    if "models_dir" in d:
        v = str(d["models_dir"]).strip()
        if not re.fullmatch(r"[A-Za-z]:\\[^<>\"|?*]{1,200}", v):
            raise RuntimeError("Dosar invalid (ex. D:\\AI\\ollama\\models).")
        c["models_dir"] = v; changed.append("models_dir")
    for k in ("embed_model", "default_model", "ocr_model"):
        if k in d:
            v = str(d[k]).strip()
            if v and not _MODEL_RE.match(v):
                raise RuntimeError("Nume de model invalid.")
            c[k] = v; changed.append(k)
    if "lan" in d:
        c["lan"] = bool(d["lan"]); changed.append("lan")
    if "debug" in d:
        c["debug"] = bool(d["debug"]); changed.append("debug")
    _save(c)
    if IS_WINDOWS and _exe().exists() and set(changed) & {"keep_alive", "context", "models_dir", "debug"}:
        was = running()
        register_task()
        if was:
            stop_service()
            start_service()
    return changed


# ================================================================== modele
_pulls: dict = {}       # nume → {status, total, completed, error, done, cancel}


_OFFLOAD_RE = re.compile(r"offloaded (\d+)/(\d+) layers to GPU")
_gl_cache: dict = {}


def _gpu_layers(digest: str):
    """[pe_placă, total] din ultima încărcare a modelului în jurnal, sau None."""
    digest = (digest or "").split(":")[-1].lower()
    if not re.fullmatch(r"[0-9a-f]{64}", digest):
        return None
    p = AI_DIR / "ollama.log"
    try:
        st = p.stat()
    except OSError:
        return None
    key = (digest, st.st_mtime, st.st_size)
    if key in _gl_cache:
        return _gl_cache[key]
    try:
        with open(p, "rb") as f:
            f.seek(max(0, st.st_size - 4_000_000))
            lines = f.read().decode("utf-8", "replace").splitlines()
    except OSError:
        return None
    res = None
    tag = "sha256-" + digest
    for i in range(len(lines) - 1, -1, -1):
        if tag in lines[i]:
            for j in range(i, max(-1, i - 800), -1):
                mt = _OFFLOAD_RE.search(lines[j])
                if mt:
                    res = [int(mt.group(1)), int(mt.group(2))]
                    break
            if res:
                break
    if len(_gl_cache) > 50:
        _gl_cache.clear()
    _gl_cache[key] = res
    return res


_blob_cache: dict = {}


def _info(name: str) -> dict:
    """Date fixe despre model din /api/show (fișierul GGUF și capabilitățile), ținute minte."""
    if name not in _blob_cache:
        try:
            d = api("/api/show", {"model": name}, timeout=10)
        except Exception:
            return {"blob": "", "caps": []}
        mt = re.search(r"sha256-([0-9a-f]{64})", d.get("modelfile") or "")
        _blob_cache[name] = {"blob": mt.group(1) if mt else "", "caps": list(d.get("capabilities") or [])}
    return _blob_cache[name]


def _blob_digest(name: str) -> str:
    """Fișierul GGUF al modelului (digest-ul din /api/ps e al manifestului, nu al fișierului)."""
    return _info(name)["blob"]


def caps(name: str) -> list:
    return _info(name)["caps"]


def models() -> dict:
    # Ollama poate întoarce „models”: null când lista e goală
    tags = api("/api/tags", timeout=10).get("models") or []
    loaded = {(m.get("name") or m.get("model")): m for m in (api("/api/ps", timeout=5).get("models") or [])}
    for m in tags:
        m["name"] = m.get("name") or m.get("model") or "?"
        m["details"] = m.get("details") or {}
        m["loaded"] = loaded.get(m["name"])
        m["caps"] = caps(m["name"])
        if m["loaded"] and not m["loaded"].get("size_vram"):
            # unele modele (ex. bge-m3) apar cu 0 VRAM din cauza contabilității Ollama;
            # jurnalul spune câte straturi sunt de fapt pe placă
            m["loaded"]["gpu_layers"] = _gpu_layers(_blob_digest(m["name"]))
    return {"models": tags, "pulls": {k: {x: v[x] for x in ("status", "total", "completed", "error", "done")} for k, v in _pulls.items()},
            "suggest": SUGGEST}


def check_name(name: str) -> str:
    name = (name or "").strip()
    if not _MODEL_RE.match(name):
        raise RuntimeError("Nume de model invalid (ex. qwen3:8b).")
    return name


def pull(name: str):
    name = check_name(name)
    _blob_cache.pop(name, None)
    if name in _pulls and not _pulls[name]["done"]:
        raise RuntimeError("Modelul se descarcă deja.")
    st = {"status": "pornește", "total": 0, "completed": 0, "error": "", "done": False, "cancel": False}
    _pulls[name] = st

    def run():
        try:
            # timp mare de așteptare între mesaje: la verificarea straturilor mari Ollama poate tăcea câteva minute
            with _req("/api/pull", {"model": name, "name": name, "stream": True}, timeout=1800) as r:
                for line in r:
                    if st["cancel"]:
                        st.update(error="Oprit.", done=True)
                        return
                    try:
                        j = json.loads(line)
                    except ValueError:
                        continue
                    if j.get("error"):
                        raise RuntimeError(j["error"])
                    st["status"] = j.get("status", st["status"])
                    if j.get("total") and j["total"] >= st["total"] * 0.5:     # afișăm stratul mare, nu fișierele mici de la final
                        st["total"], st["completed"] = j["total"], j.get("completed", 0)
            st.update(status="gata", done=True)
        except urllib.error.HTTPError as e:
            try:
                msg = json.loads(e.read()).get("error")
            except Exception:
                msg = str(e)
            st.update(error=msg or str(e), done=True)
        except Exception as e:  # noqa: BLE001
            # dacă legătura s-a întrerupt, verificăm dacă modelul a ajuns totuși complet pe disc
            if _installed(name):
                st.update(status="gata", error="", done=True)
            else:
                st.update(error=("Descărcarea s-a întrerupt (" + str(e)[:120] + "). Apasă din nou Descarcă: continuă de unde a rămas."), done=True)
    threading.Thread(target=run, daemon=True, name="ollama-pull").start()


def _installed(name: str) -> bool:
    try:
        names = {m.get("name") or m.get("model") for m in (api("/api/tags", timeout=10).get("models") or [])}
    except RuntimeError:
        return False
    return name in names or (":" not in name and name + ":latest" in names)


def cancel_pull(name: str):
    if name in _pulls:
        _pulls[name]["cancel"] = True


def delete(name: str):
    _blob_cache.pop(name, None)
    name = check_name(name)
    api("/api/delete", {"model": name, "name": name}, method="DELETE")
    _pulls.pop(name, None)


def _is_embed(name: str) -> bool:
    try:
        caps = api("/api/show", {"model": name}, timeout=20).get("capabilities") or []
        if caps:
            return "embedding" in caps and "completion" not in caps
    except RuntimeError:
        pass
    return bool(re.search(r"embed|bge|e5-|minilm|arctic-embed", name, re.I))


def load(name: str, unload=False):
    name = check_name(name)
    ka = 0 if unload else cfg()["keep_alive"]
    if _is_embed(name):
        api("/api/embed", {"model": name, "input": "test", "keep_alive": ka}, timeout=300)
        return
    try:
        api("/api/generate", {"model": name, "keep_alive": ka}, timeout=300)
    except RuntimeError as e:
        if "does not support generate" in str(e):          # siguranță: model de embedding nerecunoscut după nume
            api("/api/embed", {"model": name, "input": "test", "keep_alive": ka}, timeout=300)
        else:
            raise


def show(name: str) -> dict:
    d = api("/api/show", {"model": check_name(name)}, timeout=20)
    info = d.get("model_info") or {}
    ctx = next((v for k, v in info.items() if k.endswith(".context_length")), None)
    return {"details": d.get("details", {}), "parameters": d.get("parameters", ""), "context_length": ctx,
            "capabilities": d.get("capabilities", []), "license": (d.get("license") or "")[:600]}


# ================================================================== chat
def chat_stream(body: dict, extra_first: dict | None = None):
    """Generator NDJSON: trimite mai departe răspunsul lui Ollama, linie cu linie."""
    if extra_first:
        yield json.dumps(extra_first, ensure_ascii=False) + "\n"
    for attempt in (1, 2):
        try:
            done = False
            with _req("/api/chat", body, timeout=600) as r:
                for line in r:
                    t = line.decode("utf-8", "replace")
                    if '"done":true' in t.replace(" ", ""):
                        done = True
                    yield t
            if not done:
                yield json.dumps({"error": "Ollama a închis răspunsul înainte de final (posibil lipsă de memorie pe placa "
                                           "video sau model oprit). Detalii în AI → Ollama → jurnal."}, ensure_ascii=False) + "\n"
            return
        except urllib.error.HTTPError as e:
            try:
                msg = json.loads(e.read()).get("error")
            except Exception:
                msg = str(e)
            if attempt == 1 and "think" in body and "think" in (msg or "").lower():
                body = {k: v for k, v in body.items() if k != "think"}     # modelul nu știe „gândire”: reîncercăm fără
                continue
            yield json.dumps({"error": msg or str(e)}, ensure_ascii=False) + "\n"
            return
        except Exception as e:  # noqa: BLE001
            yield json.dumps({"error": "Ollama nu răspunde: " + str(e)[:200]}, ensure_ascii=False) + "\n"
            return


# ------------------------------------------------------------------ imagini în chat
_IMG_RE = re.compile(r"[0-9a-f]{64}")
MAX_IMG = 15 * 1024 * 1024


def _img_dir(user: str) -> Path:
    d = CHATS_DIR / "img" / re.sub(r"[^A-Za-z0-9._-]", "_", user)
    d.mkdir(parents=True, exist_ok=True)
    return d


def _img_kind(b: bytes) -> str:
    if b[:3] == b"\xff\xd8\xff":
        return "jpg"
    if b[:8] == b"\x89PNG\r\n\x1a\n":
        return "png"
    return ""


def image_save(user: str, data: bytes) -> str:
    if not data or len(data) > MAX_IMG:
        raise RuntimeError("Imaginea lipsește sau e prea mare (maxim 15 MB).")
    kind = _img_kind(data)
    if not kind:
        raise RuntimeError("Sunt acceptate doar imagini JPEG sau PNG.")
    h = hashlib.sha256(data).hexdigest()
    p = _img_dir(user) / f"{h}.{kind}"
    if not p.exists():
        tmp = p.with_suffix(".tmp")
        tmp.write_bytes(data)
        tmp.replace(p)
    return h


def image_path(user: str, h: str) -> Path:
    if not _IMG_RE.fullmatch(h or ""):
        raise RuntimeError("Imagine invalidă.")
    for ext in ("jpg", "png"):
        p = _img_dir(user) / f"{h}.{ext}"
        if p.exists():
            return p
    raise RuntimeError("Imaginea nu mai există.")


def image_b64(user: str, h: str) -> str:
    import base64
    return base64.b64encode(image_path(user, h).read_bytes()).decode()


def _img_gc(user: str):
    """Șterge imaginile care nu mai apar în nicio conversație (cele mai vechi de o zi)."""
    used = {h for c in chats(user) for m in c.get("messages", []) for h in (m.get("images") or [])}
    now = time.time()
    for p in _img_dir(user).iterdir():
        if p.stem not in used and now - p.stat().st_mtime > 86400:
            try:
                p.unlink()
            except OSError:
                pass


def _chat_file(user: str) -> Path:
    CHATS_DIR.mkdir(parents=True, exist_ok=True)
    return CHATS_DIR / (re.sub(r"[^A-Za-z0-9._-]", "_", user) + ".json")


def chats(user: str) -> list:
    try:
        return json.loads(_chat_file(user).read_text(encoding="utf-8"))
    except Exception:
        return []


def save_chat(user: str, chat: dict) -> dict:
    lst = chats(user)
    cid = str(chat.get("id") or "")
    if not re.fullmatch(r"[a-z0-9]{8,16}", cid):
        cid = secrets.token_hex(6)
    msgs = [{"role": m.get("role"), "content": str(m.get("content", ""))[:200000], **({"sources": m["sources"]} if m.get("sources") else {}),
             **({"images": [h for h in m["images"] if isinstance(h, str) and _IMG_RE.fullmatch(h)][:10]} if m.get("images") else {})}
            for m in (chat.get("messages") or [])[-200:] if m.get("role") in ("user", "assistant", "system")]
    item = {"id": cid, "title": str(chat.get("title") or (msgs[0]["content"][:60] if msgs else "Conversație"))[:80],
            "model": str(chat.get("model", ""))[:200], "docs": str(chat.get("docs") or "")[:20], "updated": int(time.time()), "messages": msgs}
    lst = [x for x in lst if x["id"] != cid]
    lst.insert(0, item)
    lst = lst[:100]
    _chat_file(user).write_text(json.dumps(lst, ensure_ascii=False), encoding="utf-8")
    return item


def delete_chat(user: str, cid: str):
    lst = [x for x in chats(user) if x["id"] != cid]
    _chat_file(user).write_text(json.dumps(lst, ensure_ascii=False), encoding="utf-8")
    try:
        _img_gc(user)
    except OSError:
        pass


# ================================================================== acces din rețeaua locală (chei API)
def _hash(k: str) -> str:
    return hashlib.sha256(k.encode()).hexdigest()


def key_create(name: str) -> str:
    name = re.sub(r"[\x00-\x1f]", "", (name or "").strip())[:60] or "cheie"
    c = cfg()
    raw = "sm-ai-" + secrets.token_urlsafe(32)
    c["keys"].append({"id": secrets.token_hex(4), "name": name, "hash": _hash(raw), "prefix": raw[:10] + "…",
                      "created": int(time.time()), "last_used": None, "uses": 0, "last_ip": ""})
    _save(c)
    return raw


def key_delete(kid: str):
    c = cfg()
    c["keys"] = [k for k in c["keys"] if k["id"] != kid]
    _save(c)


_usage_dirty = [0.0]


def check_key(raw: str, ip: str):
    c = cfg()
    h = _hash(raw or "")
    k = next((k for k in c["keys"] if secrets.compare_digest(k["hash"], h)), None)
    if not k:
        return None
    k.update(last_used=int(time.time()), uses=int(k.get("uses") or 0) + 1, last_ip=ip)
    if time.time() - _usage_dirty[0] > 60:          # nu scriem configurația la fiecare cerere
        _usage_dirty[0] = time.time()
        _save(c)
    else:
        CONFIG["ai"] = c
    return k


def lan_ip(ip: str) -> bool:
    try:
        a = ipaddress.ip_address(ip)
        return a.is_private or a.is_loopback
    except ValueError:
        return False


ALLOWED_V1 = {("GET", "models"), ("POST", "chat/completions"), ("POST", "completions"), ("POST", "embeddings")}
ALLOWED_NATIVE = {("GET", "tags"), ("GET", "version"), ("GET", "ps"), ("POST", "chat"), ("POST", "generate"),
                  ("POST", "embed"), ("POST", "embeddings"), ("POST", "show")}


def proxy(method: str, path: str, body: bytes):
    """Trimite cererea la Ollama și întoarce (status, content-type, generator de bucăți)."""
    r = urllib.request.Request(OLLAMA + path, data=body if method == "POST" else None, method=method,
                               headers={"Content-Type": "application/json"})
    try:
        resp = urllib.request.urlopen(r, timeout=600)
    except urllib.error.HTTPError as e:
        return e.code, e.headers.get("Content-Type", "application/json"), iter([e.read()])
    except (urllib.error.URLError, OSError):
        return 503, "application/json", iter([b'{"error":"Ollama nu ruleaza pe server."}'])

    def gen():
        with resp:
            while True:
                b = resp.read1(65536) if hasattr(resp, "read1") else resp.read(65536)
                if not b:
                    break
                yield b
    return resp.status, resp.headers.get("Content-Type", "application/json"), gen()


# ================================================================== biblioteca ollama.com (modele disponibile)
_lib_cache: dict = {}
_SIZE_RE = re.compile(r"^(?:e?\d+(?:\.\d+)?[bmk]|\d+x\d+(?:\.\d+)?b)$")


def _get_html(url: str) -> str:
    hit = _lib_cache.get(url)
    if hit and time.time() - hit[0] < 3600:
        return hit[1]
    r = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 ServerManager", "Accept": "text/html"})
    try:
        with urllib.request.urlopen(r, timeout=20) as f:
            html = f.read().decode("utf-8", "replace")
    except Exception as e:  # noqa: BLE001
        raise RuntimeError(f"Nu pot citi biblioteca de pe ollama.com: {e}")
    _lib_cache[url] = (time.time(), html)
    return html


def _txt(h: str) -> str:
    import html as H
    return re.sub(r"\s+", " ", H.unescape(re.sub(r"<[^>]+>", " ", h))).strip()


def _params_b(size: str):
    m = re.match(r"^(?:(\d+)x)?(e?)(\d+(?:\.\d+)?)([bmk])$", size.lower())
    if not m:
        return None
    n = float(m.group(3)) * (int(m.group(1)) if m.group(1) else 1)
    return n if m.group(4) == "b" else n / 1000 if m.group(4) == "m" else n / 1e6


def library(q: str = "", cap: str = "", sort: str = "") -> list:
    """Lista modelelor de pe ollama.com (prima pagină a căutării), cu descriere, capabilități, mărimi, descărcări."""
    from urllib.parse import urlencode
    params = {}
    if q:
        params["q"] = q[:80]
    if cap in ("tools", "thinking", "vision", "embedding", "cloud"):
        params["c"] = cap
    if sort == "newest":
        params["o"] = "newest"
    html = _get_html("https://ollama.com/search" + ("?" + urlencode(params) if params else ""))
    out = []
    # fiecare model e un <li x-test-model ...> ... </li>; dacă structura se schimbă, cădem pe linkurile /library/<nume>
    items = re.findall(r"<li[^>]*x-test-model[^>]*>(.*?)</li>", html, flags=re.S)
    for it in items:
        name = re.search(r"x-test-search-response-title[^>]*>(.*?)<", it, re.S)
        href = re.search(r'href="/library/([^"/?#]+)"', it)
        nm = (name and _txt(name.group(1))) or (href and href.group(1))
        if not nm or nm in [x["name"] for x in out]:
            continue
        desc = re.search(r"<p[^>]*>(.*?)</p>", it, re.S)
        caps = [_txt(x) for x in re.findall(r"x-test-capability[^>]*>(.*?)<", it, re.S)]
        sizes = [_txt(x) for x in re.findall(r"x-test-size[^>]*>(.*?)<", it, re.S)]
        pulls = re.search(r"x-test-pull-count[^>]*>(.*?)<", it, re.S)
        tags = re.search(r"x-test-tag-count[^>]*>(.*?)<", it, re.S)
        upd = re.search(r"x-test-updated[^>]*>(.*?)<", it, re.S)
        out.append({"name": nm, "desc": _txt(desc.group(1)) if desc else "", "caps": [c for c in caps if c],
                    "sizes": [{"s": z, "b": _params_b(z)} for z in sizes if z],
                    "pulls": _txt(pulls.group(1)) if pulls else "", "tags": _txt(tags.group(1)) if tags else "",
                    "updated": _txt(upd.group(1)) if upd else ""})
    if not out:
        # structura alternativă: un link /library/<nume> al cărui text conține totul în ordine:
        # nume, descriere, capabilități, mărimi, „X Pulls”, „N Tags”, „Updated …”
        CAPS = {"tools", "thinking", "vision", "embedding", "cloud", "audio"}
        for nm, inner in re.findall(r'<a[^>]+href="/library/([A-Za-z0-9._-]+)"[^>]*>(.*?)</a>', html, flags=re.S):
            if nm in [x["name"] for x in out]:
                continue
            words = [_txt(w) for w in re.split(r"<[^>]+>", inner)]
            words = [w for w in words if w]
            if words and words[0] == nm:
                words = words[1:]
            caps = [w for w in words if w.lower() in CAPS]
            sizes = [w for w in words if _SIZE_RE.match(w)]
            text = " ".join(words)
            pulls = re.search(r"([\d.,]+[KMB]?)\s*Pulls", text)
            tags = re.search(r"(\d+)\s*Tags", text)
            upd = re.search(r"Updated\s+(.+?)$", text)
            desc = next((w for w in words if len(w) > 25 and w.lower() not in CAPS), "")
            out.append({"name": nm, "desc": desc, "caps": caps, "sizes": [{"s": z, "b": _params_b(z)} for z in sizes],
                        "pulls": pulls.group(1) if pulls else "", "tags": tags.group(1) if tags else "",
                        "updated": upd.group(1) if upd else ""})
    return out[:80]


def library_tags(name: str) -> list:
    """Variantele unui model (ex. qwen3:8b, qwen3:14b-q8_0) cu mărimea fișierului, de pe ollama.com/library/<nume>/tags."""
    if not re.fullmatch(r"[A-Za-z0-9._-]{1,80}", name or ""):
        raise RuntimeError("Nume invalid.")
    html = _get_html(f"https://ollama.com/library/{name}/tags")
    out, seen = [], set()
    for m in re.finditer(r'href="/library/(' + re.escape(name) + r':[A-Za-z0-9._-]+)"', html):
        tag = m.group(1)
        if tag in seen:
            continue
        seen.add(tag)
        tail = _txt(html[m.end(): m.end() + 1500])
        size = re.search(r"(\d+(?:\.\d+)?\s?[KMGT]B)\b", tail)
        ctx = re.search(r"(\d+K)\s+context", tail)
        out.append({"tag": tag, "size": size.group(1).replace(" ", "") if size else "", "context": ctx.group(1) if ctx else ""})
    return out[:120]



# ================================================================== jurnal și placa folosită
def _log_path() -> Path:
    return AI_DIR / "ollama.log"


def log_tail(lines: int = 300) -> str:
    p = _log_path()
    if not p.exists():
        return ""
    with open(p, "rb") as f:
        f.seek(0, 2)
        size = f.tell()
        f.seek(max(0, size - 400_000))
        data = f.read().decode("utf-8", "replace")
    return "\n".join(data.splitlines()[-max(20, min(int(lines), 2000)):])


def compute_info() -> dict:
    """Ce a găsit Ollama la ultima pornire: placa video (CUDA) sau doar procesorul; ce biblioteci CUDA are."""
    out = {"compute": [], "compute_gpu": None, "libs": []}
    try:
        lib = Path(cfg()["install_dir"]) / "lib" / "ollama"
        out["libs"] = sorted(d.name for d in lib.iterdir() if d.is_dir()) if lib.exists() else []
    except OSError:
        pass
    txt = log_tail(4000)
    if not txt:
        return out
    # ultimul bloc de linii „inference compute” (după ultima pornire)
    starts = [m.start() for m in re.finditer(r'msg="Listening on', txt)]
    seg = txt[starts[-1]:] if starts else txt
    comp = []
    for line in seg.splitlines():
        if 'msg="inference compute"' not in line:
            continue
        def g(k, line=line):
            m = re.search(r'\b' + k + r'=(?:"([^"]*)"|(\S+))', line)
            return "" if not m else (m.group(1) if m.group(1) is not None else m.group(2))
        comp.append({"library": g("library"), "name": g("name"), "description": g("description"), "compute": g("compute"),
                     "driver": g("driver"), "total": g("total"), "available": g("available")})
    if comp:
        out["compute"] = comp
        out["compute_gpu"] = any(c["library"].lower().startswith(("cuda", "rocm", "vulkan")) for c in comp)
    return out


# ------------------------------------------------------------------ supraveghere: Ollama pornit fără placă video
def driver_version() -> str:
    try:
        from . import gpu
        g = (gpu._state.get("gpus") or [{}])[0]
        return str(g.get("driver_version") or "")
    except Exception:  # noqa: BLE001
        return ""


def driver_ok() -> bool | None:
    v = driver_version()
    if not v:
        return None
    try:
        parts = [int(x) for x in v.split(".")[:2]]
        return parts >= [551, 61]
    except ValueError:
        return None


_watch = {"started": False, "seen": "", "tries": 0, "last": ""}


def _watch_loop():
    """La pornirea serverului, Ollama poate porni înainte ca driverul plăcii video să fie gata și rămâne pe procesor.
    Dacă placa e văzută de nvidia-smi, driverul e destul de nou, dar Ollama rulează doar pe procesor, îl repornim
    (de cel mult 2 ori pentru aceeași pornire a lui)."""
    import logging
    log = logging.getLogger("servermanager")
    while True:
        time.sleep(60)
        try:
            if not running() or driver_ok() is not True:
                continue
            info = compute_info()
            if info.get("compute_gpu") is not False:
                continue
            txt = log_tail(4000)
            starts = re.findall(r'time=(\S+) [^\n]*msg="Listening on', txt)
            mark = starts[-1] if starts else ""
            if mark != _watch["seen"]:
                _watch.update(seen=mark, tries=0)
            if _watch["tries"] >= 2:
                continue
            _watch["tries"] += 1
            log.warning("Ollama rulează fără placa video deși driverul e bun; îl repornesc (încercarea %d)", _watch["tries"])
            stop_service()
            time.sleep(5)
            start_service()
            _watch["last"] = time.strftime("%Y-%m-%d %H:%M:%S")
            new = re.findall(r'time=(\S+) [^\n]*msg="Listening on', log_tail(4000))
            if new:
                _watch["seen"] = new[-1]   # numărăm încercările pe pornirea nouă doar dacă iar iese pe procesor
        except Exception as e:  # noqa: BLE001
            log.warning("supravegherea Ollama: %s", e)


def start_watch():
    if IS_WINDOWS and not _watch["started"]:
        _watch["started"] = True
        threading.Thread(target=_watch_loop, daemon=True, name="ollama-gpu-watch").start()


def fit_history(msgs: list, num_ctx: int, reserve: int) -> tuple[list, int]:
    """Păstrează mesajele cele mai noi care încap în context (estimare: ~3 caractere pe token), ca modelul să aibă
    loc și pentru documente, raționament și răspuns. Întoarce (mesaje, câte au fost scoase)."""
    budget = max(1000, (num_ctx - reserve) * 3)
    sys_ = [m for m in msgs if m["role"] == "system"]
    rest = [m for m in msgs if m["role"] != "system"]
    used = sum(len(m.get("content", "")) for m in sys_) + sum(3000 for m in rest if m.get("images"))
    keep = []
    for m in reversed(rest):
        n = len(m.get("content", "")) + (3000 * len(m.get("images") or []))
        if keep and used + n > budget:
            break
        keep.append(m)
        used += n
    keep.reverse()
    return sys_ + keep, len(rest) - len(keep)
