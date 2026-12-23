"""Datele ARK Manager dintr-o copie făcută de el (.arkbak), pentru un Windows nou pe care managerul nu are încă date.

Managerul își restaurează singur copiile din panoul lui; fără config.json ar porni însă gol, iar cu unul criptat de alt
Windows nu ar lăsa pe nimeni să intre, deci prima restaurare se face de aici. config.json se scrie exact cum e în copie: după
câmpul „fromCopy”, managerul știe să cripteze secretele la prima pornire. Formatul e cel din src/appbackup.js: „ARKMGRB1”, sare, iv, etichetă, apoi
AES-256-GCM (cheie scrypt din parolă) peste un JSON arhivat gzip cu fișierele din data și amprentele lor.
"""
import base64
import gzip
import hashlib
import json
from datetime import datetime
from pathlib import Path

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt

from . import appbackup, arksetup, reinstall, safecopy
from .config import read_json

MAGIC = b"ARKMGRB1"
MAX = 512 * 1024 * 1024


class ArkCopyError(arksetup.SetupError):
    pass


def needed() -> bool:
    """Programul e la loc, dar nu are date folosibile: lipsesc, sunt deteriorate sau criptate cu cheia altui Windows."""
    try:
        d = arksetup._dir()
    except arksetup.SetupError:
        return False
    try:
        arksetup._config(d)
        return False
    except arksetup.SetupError:
        return True


def default_dir() -> str:
    return appbackup.ARK.read().get("dest") or str(read_json(reinstall.OLD_FILE, {}).get("ark_backup") or "")


def files(folder: str) -> list:
    p = Path(str(folder or "").strip())
    if not str(folder or "").strip() or not p.is_absolute():
        raise ArkCopyError("Alege dosarul în care ARK Manager își face copiile.")
    try:
        found = [(f.stat(), f.name) for f in p.iterdir() if f.suffix.lower() == ".arkbak" and f.is_file()]
    except OSError as e:
        raise ArkCopyError(f"Nu pot citi {p}: {e.strerror or e}") from None
    return [{"name": n, "size": s.st_size, "time": datetime.fromtimestamp(s.st_mtime).isoformat(timespec="seconds")}
            for s, n in sorted(found, key=lambda x: x[0].st_mtime, reverse=True)[:60]]


def _open(raw: bytes, password: str) -> dict:
    """Fișierele din copie, {cale relativă la data: conținut}, cu amprentele verificate."""
    if len(raw) < 52 or raw[:8] != MAGIC:
        raise ArkCopyError("Fișierul nu e o copie ARK Manager.")
    key = Scrypt(salt=raw[8:24], length=32, n=1 << 15, r=8, p=1).derive(password.encode())
    try:
        plain = AESGCM(key).decrypt(raw[24:36], raw[52:] + raw[36:52], None)
    except InvalidTag:
        raise ArkCopyError("Parolă greșită sau fișier deteriorat.") from None
    try:
        b = json.loads(gzip.decompress(plain))
        if b.get("format") != 1:
            raise ArkCopyError("Copia e făcută de o versiune mai nouă a ARK Manager, cu alt format. Actualizează Server Manager.")
        out = {f["path"]: base64.b64decode(f["data"]) for f in b["files"]}
        sums = {f["path"]: f["sha256"] for f in b["files"]}
    except (OSError, EOFError, ValueError, KeyError, TypeError, AttributeError):
        raise ArkCopyError("Conținutul copiei nu poate fi citit.") from None
    if any(hashlib.sha256(c).hexdigest() != sums[n] for n, c in out.items()):
        raise ArkCopyError("Copia e deteriorată: un fișier nu corespunde amprentei lui.")
    if "config.json" not in out or not all(safecopy._safe_rel(n) for n in out):
        raise ArkCopyError("Conținutul copiei nu e cel așteptat.")
    return out


def restore(folder: str, name: str, password: str) -> dict:
    d = arksetup._dir()
    if not needed():
        raise ArkCopyError("ARK Manager are deja date. O copie se restaurează din panoul lui: Panel settings → Backup.")
    if safecopy.ark_running():
        raise ArkCopyError("ARK Manager rulează. Oprește sarcina „ARK Ascended Manager” din Sarcini programate, apoi încearcă din nou.")
    if name not in {f["name"] for f in files(folder)}:
        raise ArkCopyError("Copia nu mai există în dosar.")
    p = Path(folder.strip()) / name
    if p.stat().st_size > MAX:
        raise ArkCopyError("Fișierul e prea mare pentru o copie ARK Manager.")
    out = _open(p.read_bytes(), password)
    conf = json.loads(out["config.json"])
    if "state.json" in out:                       # PID-urile de pe Windows-ul vechi pot fi acum ale altor procese
        st = json.loads(out["state.json"])
        for v in st.values():
            if isinstance(v, dict):
                v.update(pid=None, startedAt=None)
        out["state.json"] = json.dumps(st, indent=2).encode()
    safecopy.write_ark_data(d, out)
    return {"servers": len(conf.get("servers") or []), "files": len(out)}
