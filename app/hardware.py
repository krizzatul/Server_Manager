"""Configurația calculatorului pe care rulează panoul: procesor, memorie, placă de bază, BIOS, plăci video, discuri,
rețea, sunet, monitoare și Windows. Datele vin din WMI/CIM și din modulul Storage (o singură rulare PowerShell),
păstrate 10 minute în memorie: componentele nu se schimbă des, iar interogarea durează câteva secunde."""
import json
import platform
import socket
import threading
import time

import psutil

from .config import IS_WINDOWS

_cache = {"t": 0, "data": None}
_lock = threading.Lock()
TTL = 600

PS_SCRIPT = r"""
function D($d) { if ($d) { try { return ([datetime]$d).ToString('yyyy-MM-dd HH:mm') } catch { return "$d" } } else { return $null } }
function Safe($blk) { try { & $blk } catch { $null } }
$cs  = Get-CimInstance Win32_ComputerSystem
$csp = Safe { Get-CimInstance Win32_ComputerSystemProduct }
$os  = Get-CimInstance Win32_OperatingSystem
$bios = Get-CimInstance Win32_BIOS
$bb  = Get-CimInstance Win32_BaseBoard
$enc = Safe { Get-CimInstance Win32_SystemEnclosure }
$sb  = Safe { Confirm-SecureBootUEFI -ErrorAction Stop }
$tpm = Safe { Get-CimInstance -Namespace root\cimv2\security\microsofttpm -ClassName Win32_Tpm -ErrorAction Stop }
$cv  = Safe { Get-ItemProperty 'HKLM:\SOFTWARE\Microsoft\Windows NT\CurrentVersion' }
# 1 = BIOS clasic (Legacy), 2 = UEFI; dacă valoarea lipsește, ne uităm ce încărcător folosește Windows
$fw = Safe { [int](Get-ItemProperty 'HKLM:\System\CurrentControlSet\Control' -Name PEFirmwareType -ErrorAction Stop).PEFirmwareType }
if (-not $fw) {
  $bl = Safe { (bcdedit /enum '{current}' | Select-String 'path') -join ' ' }
  if ($bl -match 'winload\.efi') { $fw = 2 } elseif ($bl -match 'winload\.exe') { $fw = 1 }
}

$cpus = @(Get-CimInstance Win32_Processor | ForEach-Object { [ordered]@{
  name = "$($_.Name)".Trim(); maker = $_.Manufacturer; socket = $_.SocketDesignation; cores = $_.NumberOfCores
  threads = $_.NumberOfLogicalProcessors; max_mhz = $_.MaxClockSpeed; cur_mhz = $_.CurrentClockSpeed
  l2_kb = $_.L2CacheSize; l3_kb = $_.L3CacheSize; virt = $_.VirtualizationFirmwareEnabled; arch = $_.Architecture
  id = $_.ProcessorId; load = $_.LoadPercentage } })

$memTypes = @{20='DDR';21='DDR2';24='DDR3';26='DDR4';30='LPDDR4';34='DDR5';35='LPDDR5'}
$ram = @(Get-CimInstance Win32_PhysicalMemory | ForEach-Object { [ordered]@{
  slot = $_.DeviceLocator; bank = $_.BankLabel; size = [int64]$_.Capacity; speed = $_.Speed
  configured = $_.ConfiguredClockSpeed; maker = "$($_.Manufacturer)".Trim(); part = "$($_.PartNumber)".Trim()
  serial = "$($_.SerialNumber)".Trim(); type = $memTypes[[int]$_.SMBIOSMemoryType]; form = $_.FormFactor
  voltage = $_.ConfiguredVoltage } })
$arr = @(Get-CimInstance Win32_PhysicalMemoryArray)
$slots = ($arr | Measure-Object -Property MemoryDevices -Sum).Sum
$maxram = ($arr | Measure-Object -Property MaxCapacityEx -Sum).Sum

$gpus = @(Get-CimInstance Win32_VideoController | ForEach-Object {
  $vram = $_.AdapterRAM
  # AdapterRAM e limitat la 4 GB; valoarea reală e în registrul driverului (HardwareInformation.qwMemorySize)
  $name = $_.Name
  $q = Get-ChildItem 'HKLM:\SYSTEM\CurrentControlSet\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}' -ErrorAction SilentlyContinue |
    ForEach-Object { Get-ItemProperty $_.PSPath -ErrorAction SilentlyContinue } |
    Where-Object { $_.DriverDesc -eq $name -and $_.'HardwareInformation.qwMemorySize' } | Select-Object -First 1
  if ($q) { $vram = [int64]$q.'HardwareInformation.qwMemorySize' }
  [ordered]@{ name = $name; maker = $_.AdapterCompatibility; vram = $vram; driver = $_.DriverVersion; driver_date = (D $_.DriverDate)
    res = $(if ($_.CurrentHorizontalResolution) { "$($_.CurrentHorizontalResolution) x $($_.CurrentVerticalResolution)" } else { $null })
    hz = $_.CurrentRefreshRate; status = $_.Status } })

$mons = @(Safe { Get-CimInstance -Namespace root\wmi -ClassName WmiMonitorID -ErrorAction Stop } | Where-Object { $_ } | ForEach-Object {
  $dec = { param($a) if ($a) { -join ($a | Where-Object { $_ -gt 0 } | ForEach-Object { [char]$_ }) } }
  [ordered]@{ name = (& $dec $_.UserFriendlyName); maker = (& $dec $_.ManufacturerName); serial = (& $dec $_.SerialNumberID); year = $_.YearOfManufacture } })

$disks = @(Safe { Get-PhysicalDisk } | Where-Object { $_ } | ForEach-Object {
  $pd = $_
  $r = Safe { $pd | Get-StorageReliabilityCounter -ErrorAction Stop }
  $num = $pd.DeviceId
  $dv = @(Safe { Get-Partition -DiskNumber $num -ErrorAction Stop } | Where-Object { $_.DriveLetter } | ForEach-Object { "$($_.DriveLetter):" })
  [ordered]@{ num = $num; name = $_.FriendlyName; media = "$($_.MediaType)"; bus = "$($_.BusType)"; size = [int64]$_.Size
    health = "$($_.HealthStatus)"; status = "$($_.OperationalStatus)"; serial = "$($_.SerialNumber)".Trim(); firmware = $_.FirmwareVersion
    temp = $(if ($r) { $r.Temperature } else { $null }); temp_max = $(if ($r) { $r.TemperatureMax } else { $null })
    wear = $(if ($r) { $r.Wear } else { $null }); hours = $(if ($r) { $r.PowerOnHours } else { $null })
    read_err = $(if ($r) { $r.ReadErrorsTotal } else { $null }); write_err = $(if ($r) { $r.WriteErrorsTotal } else { $null })
    volumes = $dv } })

$vols = @(Safe { Get-Volume } | Where-Object { $_.DriveLetter -or $_.FileSystemLabel } | ForEach-Object { [ordered]@{
  letter = $(if ($_.DriveLetter) { "$($_.DriveLetter):" } else { "" }); label = $_.FileSystemLabel; fs = $_.FileSystem
  size = [int64]$_.Size; free = [int64]$_.SizeRemaining; health = "$($_.HealthStatus)"; type = "$($_.DriveType)" } })

$nets = @(Safe { Get-NetAdapter -ErrorAction Stop } | Where-Object { $_ } | ForEach-Object {
  $idx = $_.ifIndex
  $ips = @(Safe { Get-NetIPAddress -InterfaceIndex $idx -ErrorAction Stop } | Where-Object { $_ -and $_.IPAddress -notlike 'fe80*' } | ForEach-Object { "$($_.IPAddress)/$($_.PrefixLength)" })
  $gw = Safe { (Get-NetIPConfiguration -InterfaceIndex $idx -ErrorAction Stop).IPv4DefaultGateway.NextHop }
  $dns = @(Safe { (Get-DnsClientServerAddress -InterfaceIndex $idx -AddressFamily IPv4 -ErrorAction Stop).ServerAddresses })
  [ordered]@{ name = $_.Name; desc = $_.InterfaceDescription; status = "$($_.Status)"; speed = $_.LinkSpeed; mac = $_.MacAddress
    physical = [bool]$_.HardwareInterface; virtual = [bool]$_.Virtual; driver = $_.DriverVersion; ips = $ips; gateway = $gw; dns = $dns } })

$sound = @(Safe { Get-CimInstance Win32_SoundDevice } | Where-Object { $_ } | ForEach-Object { [ordered]@{ name = $_.Name; maker = $_.Manufacturer; status = $_.Status } })

$out = [ordered]@{
  computer = [ordered]@{ name = $cs.Name; maker = $cs.Manufacturer; model = $cs.Model; type = $cs.SystemType; family = $cs.SystemFamily
    serial = $(if ($csp) { $csp.IdentifyingNumber } else { $null }); domain = $cs.Domain; part_of_domain = $cs.PartOfDomain
    hypervisor = $cs.HypervisorPresent; chassis = $(if ($enc) { @($enc.ChassisTypes)[0] } else { $null }) }
  os = [ordered]@{ name = $os.Caption; version = $os.Version; build = $os.BuildNumber; ubr = $(if ($cv) { $cv.UBR } else { $null })
    display = $(if ($cv) { $cv.DisplayVersion } else { $null }); arch = $os.OSArchitecture; installed = (D $os.InstallDate)
    boot = (D $os.LastBootUpTime); owner = $os.RegisteredUser; org = $os.Organization; lang = $os.MUILanguages -join ', '
    windir = $os.WindowsDirectory; product_id = $(if ($cv) { $cv.ProductId } else { $null }) }
  bios = [ordered]@{ maker = $bios.Manufacturer; version = $bios.SMBIOSBIOSVersion; date = (D $bios.ReleaseDate); serial = $bios.SerialNumber
    smbios = "$($bios.SMBIOSMajorVersion).$($bios.SMBIOSMinorVersion)"; secure_boot = $sb
    uefi = $fw; tpm = $(if ($tpm) { [ordered]@{ present = $true; enabled = $tpm.IsEnabled_InitialValue; version = $tpm.SpecVersion } } else { $null }) }
  board = [ordered]@{ maker = $bb.Manufacturer; model = $bb.Product; version = $bb.Version; serial = $bb.SerialNumber }
  cpus = $cpus
  ram = [ordered]@{ total = [int64]$cs.TotalPhysicalMemory; modules = $ram; slots = $slots; max_raw = $(if ($maxram) { [int64]$maxram } else { $null }) }
  gpus = $gpus; monitors = $mons; disks = $disks; volumes = $vols; nets = $nets; sound = $sound
}
[Console]::Out.Write(($out | ConvertTo-Json -Depth 6 -Compress))
"""


def _fallback() -> dict:
    """Pe alt sistem decât Windows (dezvoltare): ce se poate afla din psutil."""
    vm = psutil.virtual_memory()
    f = psutil.cpu_freq()
    disks = []
    vols = []
    for p in psutil.disk_partitions():
        try:
            u = psutil.disk_usage(p.mountpoint)
        except OSError:
            continue
        vols.append({"letter": p.mountpoint, "label": p.device, "fs": p.fstype, "size": u.total, "free": u.free,
                     "health": "", "type": ""})
    nets = []
    for name, addrs in psutil.net_if_addrs().items():
        st = psutil.net_if_stats().get(name)
        nets.append({"name": name, "desc": name, "status": "Up" if st and st.isup else "Down",
                     "speed": f"{st.speed} Mbps" if st and st.speed else "", "mac": next((a.address for a in addrs if a.family == psutil.AF_LINK), ""),
                     "physical": True, "virtual": False, "driver": "", "gateway": None, "dns": [],
                     "ips": [a.address for a in addrs if a.family in (socket.AF_INET, socket.AF_INET6)]})
    return {
        "computer": {"name": socket.gethostname(), "maker": "", "model": "", "type": platform.machine()},
        "os": {"name": f"{platform.system()} {platform.release()}", "version": platform.version(), "arch": platform.machine(),
               "boot": time.strftime("%Y-%m-%d %H:%M", time.localtime(psutil.boot_time()))},
        "bios": {}, "board": {},
        "cpus": [{"name": platform.processor() or "Procesor", "cores": psutil.cpu_count(False), "threads": psutil.cpu_count(),
                  "max_mhz": int(f.max) if f and f.max else None, "cur_mhz": int(f.current) if f else None}],
        "ram": {"total": vm.total, "modules": [], "slots": None, "max": None},
        "gpus": [], "monitors": [], "disks": disks, "volumes": vols, "nets": nets, "sound": [],
    }


def info(refresh: bool = False) -> dict:
    with _lock:
        if not refresh and _cache["data"] and time.time() - _cache["t"] < TTL:
            return {**_cache["data"], "collected": _cache["t"]}
        if IS_WINDOWS:
            from .winops import ps
            data = ps(PS_SCRIPT, timeout=120)
            if isinstance(data, str):
                data = json.loads(data)
        else:
            data = _fallback()
        # normalizăm listele: ConvertTo-Json scrie un singur element ca obiect, nu ca listă
        for k in ("cpus", "gpus", "monitors", "disks", "volumes", "nets", "sound"):
            v = data.get(k)
            data[k] = [] if v is None else (v if isinstance(v, list) else [v])
        for d in data.get("disks", []):
            v = d.get("volumes")
            d["volumes"] = [] if v is None else (v if isinstance(v, list) else [v])
        for n in data.get("nets", []):
            for key in ("ips", "dns"):
                v = n.get(key)
                n[key] = [] if v is None else (v if isinstance(v, list) else [v])
        mods = data.get("ram", {}).get("modules")
        data["ram"]["modules"] = [] if mods is None else (mods if isinstance(mods, list) else [mods])
        bios = data.get("bios") or {}
        bios["uefi"] = {1: "BIOS clasic (Legacy)", 2: "UEFI"}.get(bios.get("uefi"), bios.get("uefi"))
        ram = data.get("ram") or {}
        raw = ram.pop("max_raw", None)
        if raw and "max" not in ram:
            # MaxCapacityEx ar trebui să fie în KB, dar unele firmware-uri (ex: Dell) îl dau în octeți
            ram["max"] = raw * 1024 if raw * 1024 <= 64 * 1024 ** 4 else raw
        data["uptime"] = time.time() - psutil.boot_time()
        _cache.update(t=time.time(), data=data)
        return {**data, "collected": _cache["t"]}
