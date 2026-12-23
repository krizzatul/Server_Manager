# Instalează serverul web (Caddy) pentru site-ul firmei, cu HTTPS automat (Let's Encrypt).
# Rulează din PowerShell deschis ca Administrator, din dosarul ServerManager, DUPĂ instalare.ps1:
#   powershell -ExecutionPolicy Bypass -File .\instalare-site.ps1
param(
    [string]$CaddyVersion = "2.8.4",
    [switch]$Fortat
)
$ErrorActionPreference = "Stop"
$dir = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $dir

$admin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
if (-not $admin) { Write-Host "Rulează scriptul din PowerShell deschis ca Administrator." -ForegroundColor Red; exit 1 }
$vpy = Join-Path $dir ".venv\Scripts\python.exe"
if (-not (Test-Path $vpy)) { Write-Host "Rulează mai întâi instalare.ps1 (panoul Server Manager)." -ForegroundColor Red; exit 1 }

# 1. Porturile 80 și 443 trebuie să fie libere
$busy = Get-NetTCPConnection -State Listen -LocalPort 80,443 -ErrorAction SilentlyContinue |
    Where-Object { (Get-Process -Id $_.OwningProcess -ErrorAction SilentlyContinue).ProcessName -ne "caddy" }
if ($busy -and -not $Fortat) {
    Write-Host "Porturile 80/443 sunt deja folosite de:" -ForegroundColor Yellow
    $busy | ForEach-Object { $p = Get-Process -Id $_.OwningProcess -ErrorAction SilentlyContinue; Write-Host ("  port {0} - {1} (PID {2})" -f $_.LocalPort, $p.ProcessName, $_.OwningProcess) }
    Write-Host "Dacă e IIS (proces 'System'), oprește-l cu:  Stop-Service W3SVC; Set-Service W3SVC -StartupType Disabled"
    Write-Host "Apoi rulează din nou scriptul (sau cu -Fortat dacă știi ce faci)."
    exit 1
}

# 2. Caddy
$cdir = Join-Path $dir "caddy"
New-Item -ItemType Directory -Force -Path (Join-Path $cdir "logs") | Out-Null
$exe = Join-Path $cdir "caddy.exe"
if (-not (Test-Path $exe)) {
    Write-Host "Descarc Caddy $CaddyVersion..."
    [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
    $zip = Join-Path $env:TEMP "caddy.zip"
    Invoke-WebRequest "https://github.com/caddyserver/caddy/releases/download/v$CaddyVersion/caddy_${CaddyVersion}_windows_amd64.zip" -OutFile $zip -UseBasicParsing
    Expand-Archive $zip -DestinationPath $cdir -Force
    Remove-Item $zip
    Unblock-File $exe
}
& $exe version
Write-Host "✔ Caddy instalat"

# 3. Configurație (generată de Server Manager din data\config.json)
& $vpy -m app.website --enable-site --write-caddyfile
Push-Location $cdir
& $exe validate --config Caddyfile --adapter caddyfile
$ok = $LASTEXITCODE
Pop-Location
if ($ok -ne 0) { Write-Host "Configurația Caddy nu e validă — trimite-mi mesajul de mai sus." -ForegroundColor Red; exit 1 }
Write-Host "✔ Configurație validă"

# 4. Firewall: 80 (necesar și pentru obținerea certificatului) și 443
foreach ($r in @(@("ServerManager-Web-HTTP","TCP",80,"Site web (HTTP)"), @("ServerManager-Web-HTTPS","TCP",443,"Site web (HTTPS)"), @("ServerManager-Web-HTTP3","UDP",443,"Site web (HTTP/3)"))) {
    Remove-NetFirewallRule -Name $r[0] -ErrorAction SilentlyContinue
    New-NetFirewallRule -Name $r[0] -DisplayName $r[3] -Direction Inbound -Action Allow -Protocol $r[1] -LocalPort $r[2] -Profile Any | Out-Null
}
Write-Host "✔ Firewall: porturile 80 și 443 deschise"

# 5. Pornire automată la boot (ca SYSTEM)
$action = New-ScheduledTaskAction -Execute $exe -Argument "run --config Caddyfile --adapter caddyfile" -WorkingDirectory $cdir
$trigger = New-ScheduledTaskTrigger -AtStartup
$principal = New-ScheduledTaskPrincipal -UserId "SYSTEM" -LogonType ServiceAccount -RunLevel Highest
$settings = New-ScheduledTaskSettingsSet -RestartCount 999 -RestartInterval (New-TimeSpan -Minutes 1) `
    -ExecutionTimeLimit ([TimeSpan]::Zero) -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable
Register-ScheduledTask -TaskName "ServerManager-Web" -Action $action -Trigger $trigger -Principal $principal -Settings $settings -Force | Out-Null
Stop-ScheduledTask -TaskName "ServerManager-Web" -ErrorAction SilentlyContinue
Get-Process caddy -ErrorAction SilentlyContinue | Stop-Process -Force
Start-ScheduledTask -TaskName "ServerManager-Web"
Write-Host "✔ Serverul web pornește automat la boot și a fost pornit acum"

# 6. Repornește panoul ca să încarce aplicația „Site web”
Stop-ScheduledTask -TaskName "ServerManager" -TaskPath "\" -ErrorAction SilentlyContinue
Start-ScheduledTask -TaskName "ServerManager" -TaskPath "\"

# 7. Ce mai trebuie făcut
$pub = try { (Invoke-RestMethod "https://api.ipify.org" -TimeoutSec 8) } catch { "<IP-ul tău public>" }
$lan = (Get-NetIPAddress -AddressFamily IPv4 | Where-Object { $_.IPAddress -notlike "127.*" -and $_.IPAddress -notlike "169.254.*" } | Select-Object -First 1).IPAddress
Write-Host ""
Write-Host "Gata! Mai sunt doi pași, în afara serverului:" -ForegroundColor Green
Write-Host "  1) În router: redirecționează porturile TCP 80 și 443 (și UDP 443) spre $lan"
Write-Host "  2) La registrarul domeniului: înregistrări A pentru esurvey.ro și www.esurvey.ro -> $pub"
Write-Host "     NU modifica înregistrările MX / mail — emailul rămâne cum e."
Write-Host "După ce DNS-ul se propagă (de la câteva minute la câteva ore), certificatul HTTPS se obține automat."
Write-Host "Starea o vezi în panou: aplicația „Site web” -> Prezentare."
