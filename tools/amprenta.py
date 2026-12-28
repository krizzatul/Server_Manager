"""Codul versiunii, de dat utilizatorului în conversație (niciodată pe GitHub: nici în CHANGELOG, nici în commit sau PR).

Se rulează din depozitul aplicației, după ce versiunea a ajuns pe main:
    python tools/amprenta.py                 → codul commit-ului curent (HEAD)
    python tools/amprenta.py origin/main     → al altei referințe
    python tools/amprenta.py fisier.zip      → al unei arhive
"""
import io
import subprocess
import sys
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.vercode import fingerprint  # noqa: E402

ref = sys.argv[1] if len(sys.argv) > 1 else "HEAD"
data = Path(ref).read_bytes() if ref.endswith(".zip") else subprocess.run(["git", "archive", "--format=zip", ref], check=True, capture_output=True).stdout
with zipfile.ZipFile(io.BytesIO(data)) as z:
    files = [n for n in z.namelist() if not n.endswith("/")]
    prefix = next((c for c in ("", *{n.split("/", 1)[0] + "/" for n in files if "/" in n}) if c + "VERSION" in files), None)
    if prefix is None:
        sys.exit("Arhiva nu conține o aplicație (lipsește VERSION).")
    print(z.read(prefix + "VERSION").decode().strip(), fingerprint(z, prefix))
