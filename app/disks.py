"""Administrare discuri (ca „Disk Management” din Windows): discuri, partiții, volume, spațiu nealocat și operațiile uzuale.

Protecții: discul și partițiile de sistem/pornire, volumul panoului, cel cu fișierul de paginare și cele cu partajări
nu se șterg, nu se formatează și nu-și schimbă litera. Toate operațiile se fac doar cu valori validate, prin $env:SM_*.
"""
import os
import re
import threading

from .config import BASE_DIR
from .winops import WinOpsError, _as_list, _cached, _invalidate, ps

MB = 1024 * 1024
GB = 1024 * MB

_LIST_PS = r"""
function Safe($blk) { try { & $blk } catch { $null } }
$page = @(Safe { Get-CimInstance Win32_PageFileUsage } | ForEach-Object { ($_.Name).Substring(0,1).ToUpper() })
$shares = @(Safe { Get-SmbShare | Where-Object { -not $_.Special -and $_.Path } } | ForEach-Object { ($_.Path).Substring(0,1).ToUpper() })
$disks = @(Get-Disk | Sort-Object Number | ForEach-Object {
  $d = $_
  $parts = @(Safe { Get-Partition -DiskNumber $d.Number } | ForEach-Object {
    $p = $_; $v = Safe { $p | Get-Volume }
    [pscustomobject]@{ n = [int]$p.PartitionNumber; letter = $(if ($p.DriveLetter -and [int][char]$p.DriveLetter -gt 0) { [string]$p.DriveLetter } else { '' });
      offset = [int64]$p.Offset; size = [int64]$p.Size; type = [string]$p.Type; gpt = [string]$p.GptType;
      boot = [bool]$p.IsBoot; system = [bool]$p.IsSystem; active = [bool]$p.IsActive; hidden = [bool]$p.IsHidden;
      label = $(if ($v) { $v.FileSystemLabel } else { '' }); fs = $(if ($v) { $v.FileSystem } else { '' });
      free = $(if ($v) { [int64]$v.SizeRemaining } else { $null }); health = $(if ($v) { [string]$v.HealthStatus } else { '' }) }
  })
  [pscustomobject]@{ n = [int]$d.Number; model = $d.FriendlyName; serial = ([string]$d.SerialNumber).Trim(); size = [int64]$d.Size;
    style = [string]$d.PartitionStyle; status = [string]$d.OperationalStatus; health = [string]$d.HealthStatus; bus = [string]$d.BusType;
    boot = [bool]$d.IsBoot; system = [bool]$d.IsSystem; offline = [bool]$d.IsOffline; readonly = [bool]$d.IsReadOnly;
    largest = [int64]$d.LargestFreeExtent; parts = $parts }
})
[pscustomobject]@{ disks = $disks; page = $page; shares = $shares } | ConvertTo-Json -Depth 6 -Compress
"""

TYPE_RO = {"Basic": "Partiție de date", "IFS": "Partiție de date", "System": "Partiție EFI (sistem)", "Reserved": "Rezervată Microsoft (MSR)",
           "Recovery": "Recuperare", "Unknown": "Necunoscută", "FAT32": "FAT32", "Logical": "Logică", "Extended": "Extinsă"}
GPT_RECOVERY = "{de94bba4-06d1-4d40-a16a-bfd50179d6ac}"
FS_OK = ("NTFS", "ReFS", "exFAT", "FAT32")
_LETTER = re.compile(r"^[D-Zd-z]$")


def _panel_letter() -> str:
    d = os.path.splitdrive(os.path.realpath(BASE_DIR))[0]
    return d[:1].upper() if d else ""


def overview() -> dict:
    def run():
        d = ps(_LIST_PS, timeout=120) or {}
        page = {x for x in _as_list(d.get("page")) if x}
        shares = {x for x in _as_list(d.get("shares")) if x}
        panel = _panel_letter()
        disks = _as_list(d.get("disks"))
        for dk in disks:
            parts = sorted(_as_list(dk.get("parts")), key=lambda p: p["offset"])
            for p in parts:
                gpt = (p.get("gpt") or "").lower()
                kind = "recovery" if gpt == GPT_RECOVERY or p["type"] == "Recovery" else "efi" if p["type"] == "System" else \
                    "msr" if p["type"] == "Reserved" else "data"
                p["kind"] = kind
                p["type_ro"] = {"recovery": "Recuperare", "efi": "Partiție EFI de sistem", "msr": "Rezervată Microsoft"}.get(kind) or TYPE_RO.get(p["type"], p["type"])
                why = []
                if p["system"] or p["boot"]:
                    why.append("sistem / pornire")
                if p["letter"] == "C":
                    why.append("Windows")
                if p["letter"] and p["letter"] == panel:
                    why.append("aici rulează panoul")
                if p["letter"] and p["letter"] in page:
                    why.append("fișier de paginare")
                if kind != "data":
                    why.append(p["type_ro"].lower())
                p["protected"] = why
                p["shared"] = bool(p["letter"] and p["letter"] in shares)
            # spațiu nealocat (goluri > 64 MB între partiții)
            gaps, pos = [], 1 * MB
            for p in parts:
                if p["offset"] - pos >= 64 * MB:
                    gaps.append({"offset": pos, "size": p["offset"] - pos})
                pos = max(pos, p["offset"] + p["size"])
            end = dk["size"] - (1 * MB if dk.get("style") == "GPT" else 0)
            if dk.get("style") != "RAW" and end - pos >= 64 * MB:
                gaps.append({"offset": pos, "size": end - pos})
            dk["parts"], dk["free"] = parts, gaps
            dk["protected"] = bool(dk["boot"] or dk["system"] or any(p["protected"] for p in parts if p["kind"] == "data"))
        return {"disks": disks, "panel": panel}
    return _cached("disks", 10, run)


def _disk(n) -> dict:
    n = int(n)
    dk = next((d for d in overview()["disks"] if d["n"] == n), None)
    if not dk:
        raise WinOpsError("Discul nu există.")
    return dk


def _part(dn, pn) -> tuple:
    dk = _disk(dn)
    p = next((x for x in dk["parts"] if x["n"] == int(pn)), None)
    if not p:
        raise WinOpsError("Partiția nu există.")
    return dk, p


def _name(p) -> str:
    return f"{p['letter']}:" if p["letter"] else f"partiția {p['n']}"


_size_locks: dict = {}


def supported_size(dn, pn) -> dict:
    """Limitele de redimensionare. Windows le calculează încet (caută fișierele care nu se pot muta), așa că rezultatul
    se păstrează 10 minute și două cereri simultane pentru aceeași partiție nu pornesc calculul de două ori."""
    _part(dn, pn)
    key = f"disks:size:{int(dn)}:{int(pn)}"
    lock = _size_locks.setdefault(key, threading.Lock())
    with lock:
        return _cached(key, 600, lambda: _supported_size(dn, pn))


def gap_after(dk: dict, p: dict) -> int:
    """Spațiul nealocat aflat imediat după partiție (pentru extindere nu e nevoie de calculul lent)."""
    end = p["offset"] + p["size"]
    g = next((g for g in dk["free"] if abs(g["offset"] - end) <= 16 * MB), None)
    return g["size"] if g else 0


def _supported_size(dn, pn) -> dict:
    d = ps("$s = Get-PartitionSupportedSize -DiskNumber ([int]$env:SM_D) -PartitionNumber ([int]$env:SM_P); "
           "[pscustomobject]@{ min = [int64]$s.SizeMin; max = [int64]$s.SizeMax } | ConvertTo-Json -Compress",
           {"D": int(dn), "P": int(pn)}, timeout=180)
    return d or {}


def action(d: dict) -> str:
    a = d.get("action")
    env = {"D": int(d.get("disk", -1)), "P": int(d.get("part", 0) or 0)}
    if a in ("format", "delete"):
        _invalidate("disks")        # ireversibil: recitim discurile, nu ne bazăm pe lista de acum câteva secunde
    if a in ("letter", "label", "extend", "shrink", "format", "delete"):
        dk, p = _part(env["D"], env["P"])
        prot = p["protected"]
    if a == "rescan":
        ps("Update-HostStorageCache", timeout=120)
        msg = "discurile au fost recitite"
    elif a == "label":
        if not p["fs"]:
            raise WinOpsError("Partiția nu are un sistem de fișiere.")
        lab = str(d.get("label", "")).strip()
        if not re.fullmatch(r"[^\x00-\x1f\"*/:<>?\\|]{0,32}", lab):
            raise WinOpsError("Etichetă invalidă (max. 32 de caractere, fără \\ / : * ? \" < > |).")
        ps("Get-Partition -DiskNumber ([int]$env:SM_D) -PartitionNumber ([int]$env:SM_P) | Get-Volume | Set-Volume -NewFileSystemLabel $env:SM_L",
           {**env, "L": lab})
        msg = f"{_name(p)}: eticheta „{lab}”"
    elif a == "letter":
        if prot or p["shared"]:
            raise WinOpsError(f"Nu schimb litera pentru {_name(p)} ({', '.join(prot) or 'are partajări în rețea'}): programele și căile care o folosesc nu ar mai funcționa.")
        new = str(d.get("letter", "")).upper()
        if new == "":
            if not p["letter"]:
                raise WinOpsError("Partiția nu are literă.")
            ps("Remove-PartitionAccessPath -DiskNumber ([int]$env:SM_D) -PartitionNumber ([int]$env:SM_P) -AccessPath ($env:SM_OLD + ':\\')",
               {**env, "OLD": p["letter"]})
            msg = f"{p['letter']}: litera a fost scoasă"
        else:
            if not _LETTER.match(new):
                raise WinOpsError("Literă invalidă (D–Z).")
            used = {x["letter"] for dd in overview()["disks"] for x in dd["parts"] if x["letter"]}
            if new in used:
                raise WinOpsError(f"Litera {new}: e deja folosită.")
            ps("Set-Partition -DiskNumber ([int]$env:SM_D) -PartitionNumber ([int]$env:SM_P) -NewDriveLetter $env:SM_L", {**env, "L": new})
            msg = f"{_name(p)} → {new}:"
    elif a == "extend":
        if p["kind"] != "data":
            raise WinOpsError("Doar partițiile de date se pot extinde.")
        gap = gap_after(dk, p)
        if gap < 16 * MB:
            raise WinOpsError("Nu există spațiu nealocat imediat după această partiție.")
        mx = (p["size"] + gap) // MB * MB
        target = min(int(float(d.get("size_gb") or 0) * GB) or mx, mx) // MB * MB
        if target <= p["size"]:
            raise WinOpsError("Mărimea nouă trebuie să fie mai mare decât cea actuală.")
        ps("Resize-Partition -DiskNumber ([int]$env:SM_D) -PartitionNumber ([int]$env:SM_P) -Size ([uint64]$env:SM_S)", {**env, "S": target}, timeout=600)
        msg = f"{_name(p)} extinsă la {target / GB:.1f} GB"
    elif a == "shrink":
        if p["kind"] != "data":
            raise WinOpsError("Doar partițiile de date se pot micșora.")
        from .winops import _cache
        hit = _cache.get(f"disks:size:{env['D']}:{env['P']}")
        s = hit[1] if hit else {"min": 0}
        target = int(float(d.get("size_gb") or 0) * GB) // MB * MB
        if target <= 0:
            raise WinOpsError("Scrie mărimea nouă a partiției.")
        if target < int(s.get("min", 0)):
            raise WinOpsError(f"Partiția se poate micșora cel mult până la {int(s['min']) / GB:.1f} GB (sunt fișiere care nu se pot muta).")
        if target >= p["size"]:
            raise WinOpsError("Mărimea nouă trebuie să fie mai mică decât cea actuală.")
        try:
            ps("Resize-Partition -DiskNumber ([int]$env:SM_D) -PartitionNumber ([int]$env:SM_P) -Size ([uint64]$env:SM_S)", {**env, "S": target}, timeout=1800)
        except WinOpsError as e:
            if re.search(r"(?i)not enough|minimum|insufficient|extent", str(e)):
                raise WinOpsError("Windows nu poate micșora partiția atât de mult: la final sunt fișiere care nu se pot muta. Alege o mărime mai mare.")
            raise
        msg = f"{_name(p)} micșorată la {target / GB:.1f} GB"
    elif a in ("format", "delete"):
        if prot:
            raise WinOpsError(f"{_name(p)} e protejată ({', '.join(prot)}).")
        if p["shared"]:
            raise WinOpsError(f"Pe {_name(p)} există partajări în rețea; oprește-le întâi din aplicația Partajări.")
        expect = p["letter"] or str(p["n"])
        if str(d.get("confirm", "")).strip().upper().rstrip(":") != expect.upper():
            raise WinOpsError("Confirmarea nu se potrivește.")
        if a == "format":
            fs, lab = str(d.get("fs", "NTFS")), str(d.get("label", ""))[:32]
            if fs not in FS_OK:
                raise WinOpsError("Sistem de fișiere necunoscut.")
            ps("Get-Partition -DiskNumber ([int]$env:SM_D) -PartitionNumber ([int]$env:SM_P) | "
               "Format-Volume -FileSystem $env:SM_FS -NewFileSystemLabel $env:SM_L -Confirm:$false -Force | Out-Null",
               {**env, "FS": fs, "L": lab}, timeout=3600)
            msg = f"{_name(p)} formatată {fs}" + (f" „{lab}”" if lab else "")
        else:
            ps("Remove-Partition -DiskNumber ([int]$env:SM_D) -PartitionNumber ([int]$env:SM_P) -Confirm:$false", env, timeout=300)
            msg = f"{_name(p)} ștearsă ({p['size'] / GB:.1f} GB)"
    elif a == "create":
        dk = _disk(env["D"])
        if dk["offline"] or dk["readonly"]:
            raise WinOpsError("Discul e offline sau doar în citire.")
        off = int(d.get("offset", 0))
        gap = next((g for g in dk["free"] if g["offset"] == off), None)
        if not gap:
            raise WinOpsError("Spațiul nealocat nu mai există; reîmprospătează.")
        size = int(float(d.get("size_gb") or 0) * GB) or gap["size"]
        size = min(size, gap["size"]) // MB * MB
        fs, lab, letter = str(d.get("fs", "NTFS")), str(d.get("label", ""))[:32], str(d.get("letter", "")).upper()
        if fs not in FS_OK:
            raise WinOpsError("Sistem de fișiere necunoscut.")
        if letter and not _LETTER.match(letter):
            raise WinOpsError("Literă invalidă.")
        ps("$p = New-Partition -DiskNumber ([int]$env:SM_D) -Offset ([uint64]$env:SM_O) -Size ([uint64]$env:SM_S); "
           "if ($env:SM_LT) { $p | Set-Partition -NewDriveLetter $env:SM_LT } else { $p | Add-PartitionAccessPath -AssignDriveLetter }; "
           "$p = Get-Partition -DiskNumber ([int]$env:SM_D) -PartitionNumber $p.PartitionNumber; "
           "$p | Format-Volume -FileSystem $env:SM_FS -NewFileSystemLabel $env:SM_L -Confirm:$false -Force | Out-Null",
           {**env, "O": off, "S": size, "FS": fs, "L": lab, "LT": letter}, timeout=3600)
        msg = f"partiție nouă pe discul {dk['n']}: {size / GB:.1f} GB {fs}" + (f" „{lab}”" if lab else "")
    elif a in ("online", "offline", "init"):
        dk = _disk(env["D"])
        if a == "offline" and dk["protected"]:
            raise WinOpsError("Discul de sistem sau cel pe care rulează panoul nu poate fi scos offline.")
        if a == "init":
            if dk["style"] != "RAW":
                raise WinOpsError("Discul e deja inițializat.")
            ps("Initialize-Disk -Number ([int]$env:SM_D) -PartitionStyle GPT", env, timeout=120)
            msg = f"discul {dk['n']} inițializat (GPT)"
        else:
            ps("Set-Disk -Number ([int]$env:SM_D) -IsOffline $" + ("true" if a == "offline" else "false"), env, timeout=120)
            msg = f"discul {dk['n']} {'offline' if a == 'offline' else 'online'}"
    else:
        raise WinOpsError("Acțiune necunoscută.")
    _invalidate("disks")
    return msg
