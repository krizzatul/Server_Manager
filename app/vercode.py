"""Codul versiunii: dovada că arhiva descărcată de pe GitHub e chiar cea pregătită pentru tine.

Codul e o amprentă a tuturor fișierelor versiunii. Îl calculează tools/amprenta.py când se publică versiunea și îl primești
separat, în conversația cu Claude; pe GitHub nu apare nicăieri. Cine ar ajunge în contul GitHub ar putea schimba codul
aplicației, dar nu și codul primit de tine, iar panoul refuză o arhivă care nu se potrivește.
"""
import base64
import hashlib
import re
import zipfile

GROUPS = 5                          # 5 × 4 caractere = 100 de biți


def fingerprint(z: zipfile.ZipFile, prefix: str = "") -> str:
    """Aceeași valoare pentru aceleași fișiere, oricum ar fi fost făcută arhiva (ordine, comprimare, date)."""
    h = hashlib.sha256()
    names = [n for n in z.namelist() if n.startswith(prefix) and not n.endswith("/")]
    if len(names) != len(set(names)):          # două fișiere cu același nume: unul verificat, altul instalat
        raise ValueError("arhiva are nume repetate")
    for n in sorted(names, key=lambda x: x[len(prefix):].encode()):
        h.update(hashlib.sha256(n[len(prefix):].encode()).digest() + hashlib.sha256(z.read(n)).digest())
    s = base64.b32encode(h.digest()).decode()[:GROUPS * 4]
    return "-".join(s[i:i + 4] for i in range(0, len(s), 4))


def clean(code: str) -> str:
    """Codul scris de om: spațiile, liniuțele și literele mici nu contează; nici 0, 1 și 8, care nu există în cod."""
    return re.sub(r"[^A-Z2-7]", "", (code or "").upper().replace("0", "O").replace("1", "I").replace("8", "B"))


def matches(z: zipfile.ZipFile, prefix: str, code: str) -> bool:
    try:
        return clean(code) == clean(fingerprint(z, prefix))
    except (ValueError, zipfile.BadZipFile):
        return False


NOT_SAME = ("Codul nu se potrivește cu versiunea descărcată, deci nu am instalat nimic. Verifică dacă l-ai copiat întreg și dacă e pentru "
            "versiunea aceasta. Dacă se repetă, nu o instala: întreabă în conversația de unde ai codul.")
MISSING = "Scrie codul versiunii, primit în conversația în care a fost pregătită."
