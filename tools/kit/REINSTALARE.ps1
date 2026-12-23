# Pune la loc Server Manager pe un Windows reinstalat, din kitul scris de panou lângă copiile lui.
# Dublu clic pe REINSTALARE.cmd sau, din PowerShell ca Administrator:
#   powershell -ExecutionPolicy Bypass -File .\REINSTALARE.ps1
param(
    [string]$Dosar = "C:\ServerManager",
    [string]$Copie = ""        # altă copie decât cea mai nouă
)
$ErrorActionPreference = "Stop"
$kit = Split-Path -Parent $MyInvocation.MyCommand.Path
$admin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
if (-not $admin) { Write-Host "Rulează REINSTALARE.cmd sau deschide PowerShell ca Administrator." -ForegroundColor Red; exit 1 }

try { Start-Transcript (Join-Path $kit "jurnal-reinstalare.txt") -Force | Out-Null } catch {}
[Console]::OutputEncoding = [Text.Encoding]::UTF8

if (-not $Copie) {
    $c = Get-ChildItem (Split-Path -Parent $kit) -Filter "setari_*.smsafe" | Sort-Object Name -Descending | Select-Object -First 1
    if (-not $c) { Write-Host "Nu găsesc nicio copie setari_*.smsafe lângă dosarul $kit. Pune-o acolo sau folosește -Copie." -ForegroundColor Red; exit 1 }
    $Copie = $c.FullName
}
$Copie = (Resolve-Path $Copie).Path
# Windows Server are și el o sarcină „ServerManager”, în alt dosar: o căutăm doar pe a panoului (\)
if (Get-ScheduledTask -TaskName "ServerManager" -TaskPath "\" -ErrorAction SilentlyContinue) {
    Write-Host "Server Manager e deja instalat pe acest Windows. O copie se restaurează din panou: Backup, Panou și aplicații." -ForegroundColor Yellow
    exit 1
}
if (Test-Path (Join-Path $Dosar "data")) {      # Windows reinstalat fără ștergerea discului: datele vechi rămân alături
    $vechi = "$Dosar.vechi_" + (Get-Date -Format "yyyyMMdd_HHmmss")
    Rename-Item $Dosar $vechi
    Write-Host "Dosarul vechi a fost păstrat ca $vechi"
}
New-Item -ItemType Directory -Force $Dosar | Out-Null
# de la început, doar SYSTEM și Administratorii pot scrie aici: codul rulează ca SYSTEM
icacls $Dosar /inheritance:r /grant:r "*S-1-5-18:(OI)(CI)F" "*S-1-5-32-544:(OI)(CI)F" "*S-1-5-32-545:(OI)(CI)RX" /Q | Out-Null
Expand-Archive (Join-Path $kit "ServerManager.zip") $Dosar -Force
Write-Host "✔ Panoul $(Get-Content (Join-Path $kit 'versiune.txt')) copiat în $Dosar"
& powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $Dosar "instalare.ps1") -DinCopie $Copie
if ($LASTEXITCODE -ne 0) { Write-Host "Instalarea s-a oprit. Rezolvă mesajul de mai sus, șterge $Dosar și rulează din nou." -ForegroundColor Red; exit 1 }
Write-Host ""
Write-Host "Mai departe: în panou, Backup -> Reinstalare arată ce a mai rămas de făcut." -ForegroundColor Green
