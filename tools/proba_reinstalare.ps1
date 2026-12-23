# Doar în GitHub Actions: modifică Windows-ul pe care rulează. Vezi .github/workflows/reinstalare-windows.yml
param([string]$Pas)
$ErrorActionPreference = "Stop"
if ($env:GITHUB_ACTIONS -ne "true") { throw "Doar în GitHub Actions." }
[Console]::OutputEncoding = [Text.Encoding]::UTF8
$repo = Split-Path -Parent $PSScriptRoot
$sm = "C:\ServerManager"; $vpy = "$sm\.venv\Scripts\python.exe"
$env:PYTHONUTF8 = "1"

function Asteapta {
    for ($i = 0; $i -lt 90; $i++) { try { $c = New-Object Net.Sockets.TcpClient; $c.Connect("127.0.0.1", 8443); $c.Close(); return } catch { Start-Sleep 2 } }
    throw "panoul nu răspunde pe 8443"
}
if ($Pas -eq "vechi") {
    New-Item -ItemType Directory $sm | Out-Null
    Copy-Item "$repo\*" $sm -Recurse
    # contul se face altfel la tastatură; aici îl scriem direct, apoi instalarea îl găsește și îl păstrează
    $py = (Get-ItemProperty "HKLM:\SOFTWARE\Python\PythonCore\*\InstallPath" -ErrorAction SilentlyContinue | Select-Object -First 1).ExecutablePath
    if (-not $py) { $py = (Get-Command python).Source }
    Push-Location $sm
    & $py -m venv .venv; & $vpy -m pip install -q --require-hashes --only-binary ":all:" -r requirements.lock
    & $vpy -X utf8 tools\proba_reinstalare.py cont
    if ($LASTEXITCODE) { throw "contul" }
    powershell -NoProfile -ExecutionPolicy Bypass -File .\instalare.ps1
    if ($LASTEXITCODE) { throw "instalare.ps1" }
    Asteapta
    New-SmbShare -Name ProbaLucrari -Path C:\Windows\Temp -ReadAccess Everyone | Out-Null
    New-NetFirewallRule -DisplayName "Proba Plotter" -Direction Inbound -Protocol TCP -LocalPort 9100 -Action Allow | Out-Null
    & $vpy -X utf8 tools\proba_reinstalare.py vechi
    if ($LASTEXITCODE) { throw "vechi" }
    # a doua rulare a instalării nu strică nimic: conturi, diacritice, adrese permise
    Set-NetFirewallRule -Name ServerManager-Panel -RemoteAddress LocalSubnet, 203.0.113.9
    powershell -NoProfile -ExecutionPolicy Bypass -File .\instalare.ps1
    if ($LASTEXITCODE) { throw "instalare.ps1, a doua oară" }
    Asteapta
    & $vpy -X utf8 tools\proba_reinstalare.py iar
    if ($LASTEXITCODE) { throw "iar" }
} else {
  try {
    # ca pe un Windows gol: niciun Python cunoscut de sistem
    Get-ItemProperty "HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\*", "HKLM:\SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall\*", "HKCU:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\*" -ErrorAction SilentlyContinue |
        Where-Object { $_.DisplayName -like "Python 3.*" -and $_.QuietUninstallString } | ForEach-Object { Write-Host "scot $($_.DisplayName)"; cmd /c $_.QuietUninstallString }
    Get-ChildItem "HKLM:\SOFTWARE\Python" -ErrorAction SilentlyContinue | Remove-Item -Recurse -Force
    $env:PATH = "C:\Windows\System32;C:\Windows;C:\Windows\System32\WindowsPowerShell\v1.0"
    foreach ($s in "Machine", "User") {
        $p = [Environment]::GetEnvironmentVariable("PATH", $s)
        if ($p) { [Environment]::SetEnvironmentVariable("PATH", (($p -split ";" | Where-Object { $_ -notmatch "python" }) -join ";"), $s) }
    }
    Remove-Item C:\Windows\py.exe -Force -ErrorAction SilentlyContinue
    [Environment]::SetEnvironmentVariable("SM_PAROLA_COPIEI", $env:SM_PAROLA_COPIEI, "Machine")
    if (Test-Path $sm) { throw "există deja" }
    & "C:\Backup Server Manager\Reinstalare\REINSTALARE.cmd"          # exact dublul clic
    for ($i = 0; $i -lt 60 -and -not (Test-Path $vpy); $i++) { Start-Sleep 3 }
    if (-not (Test-Path $vpy)) { throw "REINSTALARE nu a ajuns la mediul Python" }
    Asteapta
    for ($i = 0; $i -lt 60 -and -not (Get-ScheduledTask ServerManager-Restart -ErrorAction SilentlyContinue); $i++) { Start-Sleep 2 }
    Start-Sleep 10; Asteapta
    Push-Location $sm
    & $vpy -c "import sys; print(sys.version, sys.base_prefix)"
    & $vpy -X utf8 "$repo\tools\proba_reinstalare.py" nou
    if ($LASTEXITCODE) { throw "nou" }
    $t = Get-ScheduledTask ServerManager -TaskPath "\"
    if ($t.Principal.UserId -ne "SYSTEM" -or $t.Actions[0].Arguments -ne "-m app.supervisor") { throw "sarcina" }
    icacls "$sm\data\config.json"
  } finally {
    Get-CimInstance Win32_Process -Filter "Name='powershell.exe'" | Where-Object { $_.ProcessId -ne $PID -and $_.CommandLine -cmatch "REINSTALARE.ps1" } | ForEach-Object { Write-Host $_.CommandLine; Stop-Process -Id $_.ProcessId -Force }
    Get-ChildItem "C:\Program Files\Python3*", "C:\hostedtoolcache\windows\Python\3.12*\x64" -ErrorAction SilentlyContinue | ForEach-Object { $_.FullName }
    Get-ItemProperty "HKLM:\SOFTWARE\Python\PythonCore\*\InstallPath" -ErrorAction SilentlyContinue | Format-List | Out-String
    Get-ChildItem "$env:TEMP\Python 3*.log" -ErrorAction SilentlyContinue | Sort-Object LastWriteTime | ForEach-Object { $_.FullName }
    $l = Get-ChildItem "$env:TEMP\Python 3.12*.log" -ErrorAction SilentlyContinue | Where-Object Name -notmatch "_\d{3}_" | Select-Object -Last 1
    if ($l) { Get-Content $l.FullName | Select-Object -Last 70 }
    Get-Content "C:\Backup Server Manager\Reinstalare\jurnal-reinstalare.txt" -Encoding UTF8 -ErrorAction SilentlyContinue
  }
}
Write-Host "OK $Pas"
