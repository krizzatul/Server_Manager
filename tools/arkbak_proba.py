"""O copie .arkbak ca cea făcută de ARK Manager, pentru teste și pentru proba pe Windows."""
import base64
import gzip
import hashlib
import json

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt

PW = "parola copiei ark"


def arkbak(files: dict, pw=PW, fmt=1, strica=False) -> bytes:
    """Ca src/appbackup.js din ICE_ARK_Manager (932df42)."""
    b = {"format": fmt, "app": "ARK Ascended Manager", "files": [
        {"path": n, "size": len(c), "sha256": hashlib.sha256(c + (b"x" if strica else b"")).hexdigest(), "data": base64.b64encode(c).decode()} for n, c in files.items()]}
    salt, iv = b"s" * 16, b"i" * 12
    enc = AESGCM(Scrypt(salt=salt, length=32, n=1 << 15, r=8, p=1).derive(pw.encode())).encrypt(iv, gzip.compress(json.dumps(b).encode()), None)
    return b"ARKMGRB1" + salt + iv + enc[-16:] + enc[:-16]
