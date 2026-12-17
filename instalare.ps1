# Instalare Server Manager pe Windows
# Rulează din PowerShell deschis ca Administrator, din dosarul ServerManager:
#   powershell -ExecutionPolicy Bypass -File .\instalare.ps1
# Implicit, panoul e accesibil doar din rețeaua locală (LocalSubnet). Pentru alte adrese, le dai explicit:
#   powershell -ExecutionPolicy Bypass -File .\instalare.ps1 -PermiteDeLa "LocalSubnet,86.120.10.5"
# Accesul din internet se face apoi din panou (Setări → Adresă publică), cu certificat și Caddy în față.

param(
    [string]$PermiteDeLa = "LocalSubnet",
    [int]$Port = 8443
)
$ErrorActionPreference = "Stop"
$dir = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $dir

$admin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
if (-not $admin) { Write-Host "Rulează scriptul din PowerShell deschis ca Administrator." -ForegroundColor Red; exit 1 }

# 1. Python
$py = $null
foreach ($c in @("py -3", "python")) {
    try { $v = & cmd /c "$c --version" 2>$null; if ($v -match "Python 3\.(1[0-9])") { $py = $c; break } } catch {}
}
if (-not $py) {
    Write-Host "Nu am găsit Python 3.10+. Îl instalez cu winget..." -ForegroundColor Yellow
    winget install -e --id Python.Python.3.12 --scope machine --accept-package-agreements --accept-source-agreements
    Write-Host "Python a fost instalat. Închide PowerShell, deschide-l din nou ca Administrator și rulează din nou scriptul." -ForegroundColor Yellow
    exit 0
}
Write-Host "✔ Python: $py"

# 2. Mediu virtual + pachete
if (-not (Test-Path ".venv")) { cmd /c "$py -m venv .venv" }
$vpy = Join-Path $dir ".venv\Scripts\python.exe"
& $vpy -m pip install --upgrade pip -q
& $vpy -m pip install -r requirements.txt -q
Write-Host "✔ Pachete instalate"

# 3. Utilizator, 2FA, certificat
& $vpy configurare.py
if ($LASTEXITCODE -ne 0) { exit 1 }

# 4. Port în config
$cfgPath = Join-Path $dir "data\config.json"
$cfg = Get-Content $cfgPath -Raw | ConvertFrom-Json
$cfg.port = $Port
$cfg | ConvertTo-Json -Depth 5 | Set-Content $cfgPath -Encoding UTF8

# 5. Regula de firewall pentru panou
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
Stop-ScheduledTask -TaskName "ServerManager" -ErrorAction SilentlyContinue
Start-ScheduledTask -TaskName "ServerManager"
# Sarcina separată care repornește managerul după actualizări (cu revenire automată dacă e nevoie)
$ra = New-ScheduledTaskAction -Execute "$env:SystemRoot\System32\WindowsPowerShell\v1.0\powershell.exe" -Argument ('-NoProfile -ExecutionPolicy Bypass -File "' + (Join-Path $dir "tools\restart.ps1") + '"') -WorkingDirectory $dir
$rs = New-ScheduledTaskSettingsSet -ExecutionTimeLimit (New-TimeSpan -Minutes 10) -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
Register-ScheduledTask -TaskName "ServerManager-Restart" -Action $ra -Principal $principal -Settings $rs -Force | Out-Null
Write-Host "✔ Serviciul pornește automat la boot și a fost pornit acum"

# 7. Jurnalizare conexiuni blocate (pentru tab-ul „Blocări firewall”)
Set-NetFirewallProfile -All -LogBlocked True -LogMaxSizeKilobytes 16384

$ip = (Get-NetIPAddress -AddressFamily IPv4 | Where-Object { $_.IPAddress -notlike "127.*" -and $_.IPAddress -notlike "169.254.*" } | Select-Object -First 1).IPAddress
Write-Host ""
Write-Host "Gata! Deschide în browser:  https://${ip}:$Port" -ForegroundColor Green
Write-Host "(Browserul va avertiza că certificatul e autosemnat — e normal; vezi README pentru acces din internet.)"
