# Creează copii de umbră (VSS) pentru volumele date. Rulat de sarcina programată „ServerManager-VSS”.
# Exemplu: powershell -File vss_snapshot.ps1 -Volumes "C:,D:"
param([string]$Volumes = "")
$ErrorActionPreference = 'Continue'
$log = Join-Path (Split-Path $PSScriptRoot -Parent) 'data\vss.log'
foreach ($v in ($Volumes -split ',' | Where-Object { $_ -match '^[A-Za-z]:$' })) {
    $r = Invoke-CimMethod -ClassName Win32_ShadowCopy -MethodName Create -Arguments @{ Volume = ($v.ToUpper() + '\'); Context = 'ClientAccessible' }
    $msg = if ($r.ReturnValue -eq 0) { "copie creată pentru $v" } else { "EROARE la $v (cod $($r.ReturnValue))" }
    Add-Content -Path $log -Value ("{0}  {1}" -f (Get-Date -Format 'yyyy-MM-dd HH:mm:ss'), $msg) -Encoding UTF8
}
