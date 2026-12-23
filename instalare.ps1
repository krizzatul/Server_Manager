# Instalare Server Manager pe Windows
# Rulează din PowerShell deschis ca Administrator, din dosarul ServerManager:
#   powershell -ExecutionPolicy Bypass -File .\instalare.ps1
# Implicit, panoul e accesibil doar din rețeaua locală (LocalSubnet). Pentru alte adrese, le dai explicit:
#   powershell -ExecutionPolicy Bypass -File .\instalare.ps1 -PermiteDeLa "LocalSubnet,86.120.10.5"
# Accesul din internet se face apoi din panou (Setări → Adresă publică), cu certificat și Caddy în față.
# Pe un Windows reinstalat, REINSTALARE.cmd din dosarul copiilor pornește acest script cu -DinCopie.
# Poate fi rulat din nou oricând: conturile, setările și accesul din internet rămân.

param(
    [string]$PermiteDeLa = "LocalSubnet",
    [int]$Port = 0,           # 0 = cel din setări sau, la prima instalare, 8443
    [string]$DinCopie = ""    # fișierul setari_*.smsafe din care se readuc conturile și setările (parola: întrebată sau în SM_PAROLA_COPIEI)
)
$ErrorActionPreference = "Stop"
$dir = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $dir

$admin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
if (-not $admin) { Write-Host "Rulează scriptul din PowerShell deschis ca Administrator." -ForegroundColor Red; exit 1 }

$env:PYTHONIOENCODING = "utf-8"; $env:PYTHONUTF8 = "1"

# 1. Python: instalat pentru toți utilizatorii (AI Hub și eSurvey Dosare rulează sub alt cont și îl folosesc pe același)
function Find-Python {
    $found = @(foreach ($r in "HKLM:\SOFTWARE\Python\PythonCore\*\InstallPath") { Get-ItemProperty $r -ErrorAction SilentlyContinue | ForEach-Object { $_.ExecutablePath } })
    $found += @("py -3", "python") | ForEach-Object { try { & cmd /c "$_ -c ""import sys; print(sys.base_prefix + chr(92) + 'python.exe')"" 2>nul" } catch {} }
    foreach ($p in $found) {
        if (-not $p -or -not (Test-Path $p) -or $p -like "C:\Users\*" -or $p -like "*\WindowsApps\*") { continue }
        $v = & $p -c "import sys; print('%d.%d' % sys.version_info[:2])" 2>$null
        if ($v -match '^3\.1[1-4]$') { return $p }
    }
}
$py = Find-Python
if (-not $py) {
    $ver = "3.12.10"
    Write-Host "Instalez Python $ver de pe python.org..." -ForegroundColor Yellow
    [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
    $ProgressPreference = "SilentlyContinue"
    $tmp = Join-Path $env:SystemRoot ("Temp\sm_" + [guid]::NewGuid().ToString("N"))
    New-Item -ItemType Directory $tmp | Out-Null
    icacls $tmp /inheritance:r /grant:r "*S-1-5-18:(OI)(CI)F" "*S-1-5-32-544:(OI)(CI)F" /Q | Out-Null
    $exe = Join-Path $tmp "python.exe"
    Invoke-WebRequest "https://www.python.org/ftp/python/$ver/python-$ver-amd64.exe" -OutFile $exe -UseBasicParsing
    $sig = Get-AuthenticodeSignature $exe
    if ($sig.Status -ne "Valid" -or $sig.SignerCertificate.Subject -notlike "*Python Software Foundation*") { Write-Host "Fișierul Python descărcat nu are semnătura așteptată; nu îl instalez." -ForegroundColor Red; exit 1 }
    $p = Start-Process $exe -ArgumentList "/quiet InstallAllUsers=1 PrependPath=1 Include_test=0" -Wait -PassThru
    Remove-Item $tmp -Recurse -Force -ErrorAction SilentlyContinue
    $py = Find-Python
    if (-not $py) { Write-Host "Python nu s-a instalat (cod $($p.ExitCode)). Instalează-l de pe python.org, cu „Install for all users”, și rulează din nou scriptul." -ForegroundColor Red; exit 1 }
}
Write-Host "✔ Python: $py"

# 2. Mediu virtual + pachete (versiuni fixe, verificate după hash). Un .venv rămas de la alt Windows sau alt Python nu mai pornește: îl refacem.
$vpy = Join-Path $dir ".venv\Scripts\python.exe"
$bun = $false
if (Test-Path $vpy) { try { & $vpy -c "import sys" 2>$null; $bun = $LASTEXITCODE -eq 0 } catch {} }
if (-not $bun) {
    if (Test-Path ".venv") { Remove-Item ".venv" -Recurse -Force }
    & $py -m venv .venv
}
if (-not (Test-Path $vpy)) { Write-Host "Mediul Python (.venv) nu a putut fi creat." -ForegroundColor Red; exit 1 }
& $vpy -m pip install -q --disable-pip-version-check --require-hashes --only-binary ":all:" -r requirements.lock
if ($LASTEXITCODE -ne 0) { Write-Host "Instalarea pachetelor Python a eșuat. Verifică accesul la internet și rulează din nou scriptul." -ForegroundColor Red; exit 1 }
Write-Host "✔ Pachete instalate"

# 3. Conturi, 2FA, certificat, port
if ($DinCopie) { & $vpy configurare.py --din-copie $DinCopie } else { & $vpy configurare.py --la-instalare }
if ($LASTEXITCODE -ne 0) { exit 1 }

# 4. Portul din setări (scris prin Python: PowerShell 5 ar strica diacriticele din config.json)
$portNou = & $vpy configurare.py --port $Port
if ($LASTEXITCODE -ne 0) { Write-Host $portNou -ForegroundColor Red; exit 1 }
$Port = [int]($portNou | Select-Object -Last 1)

# 5. Regula de firewall pentru panou
if (-not $PSBoundParameters.ContainsKey("PermiteDeLa")) {   # la o nouă rulare păstrăm adresele alese din Setări
    $vechi = Get-NetFirewallRule -Name "ServerManager-Panel" -ErrorAction SilentlyContinue
    if ($vechi) { $PermiteDeLa = @(($vechi | Get-NetFirewallAddressFilter).RemoteAddress) -join "," }
}
Remove-NetFirewallRule -Name "ServerManager-Panel" -ErrorAction SilentlyContinue
New-NetFirewallRule -Name "ServerManager-Panel" -DisplayName "Server Manager (panou web)" -Direction Inbound -Action Allow `
    -Protocol TCP -LocalPort $Port -RemoteAddress ($PermiteDeLa -split ",") -Profile Any | Out-Null
Write-Host "✔ Firewall: portul $Port deschis pentru: $PermiteDeLa"

# 6. Pornire automată (ca SYSTEM, la boot)
$action = New-ScheduledTaskAction -Execute $vpy -Argument "-m app.supervisor" -WorkingDirectory $dir
$trigger = New-ScheduledTaskTrigger -AtStartup
$principal = New-ScheduledTaskPrincipal -UserId "SYSTEM" -LogonType ServiceAccount -RunLevel Highest
$settings = New-ScheduledTaskSettingsSet -RestartCount 999 -RestartInterval (New-TimeSpan -Minutes 1) `
    -ExecutionTimeLimit ([TimeSpan]::Zero) -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable
Register-ScheduledTask -TaskName "ServerManager" -Action $action -Trigger $trigger -Principal $principal -Settings $settings -Force | Out-Null
# Sarcina separată care repornește managerul după actualizări (cu revenire automată dacă e nevoie)
$ra = New-ScheduledTaskAction -Execute "$env:SystemRoot\System32\WindowsPowerShell\v1.0\powershell.exe" -Argument ('-NoProfile -ExecutionPolicy Bypass -File "' + (Join-Path $dir "tools\restart.ps1") + '"') -WorkingDirectory $dir
$rs = New-ScheduledTaskSettingsSet -ExecutionTimeLimit (New-TimeSpan -Minutes 10) -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
Register-ScheduledTask -TaskName "ServerManager-Restart" -Action $ra -Principal $principal -Settings $rs -Force | Out-Null
# același script ca la actualizare: oprește doar procesele acestui panou, apoi îl pornește
& powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $dir "tools\restart.ps1") | Out-Null
Write-Host "✔ Serviciul pornește automat la boot și a fost pornit acum"

# 7. Jurnalizare conexiuni blocate (pentru tab-ul „Blocări firewall”)
Set-NetFirewallProfile -All -LogBlocked True -LogMaxSizeKilobytes 16384

$ip = (Get-NetIPAddress -AddressFamily IPv4 | Where-Object { $_.IPAddress -notlike "127.*" -and $_.IPAddress -notlike "169.254.*" } | Select-Object -First 1).IPAddress
Write-Host ""
$public = & $vpy configurare.py --adresa
Write-Host "Gata! Deschide în browser:  $(if ($public) { $public } else { "https://${ip}:$Port" })" -ForegroundColor Green
Write-Host "(Browserul va avertiza că certificatul e autosemnat — e normal; vezi README pentru acces din internet.)"
