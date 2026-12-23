# Repornește Server Manager (rulat de sarcina „ServerManager-Restart”, separată de panou).
# Dacă tocmai s-a instalat o actualizare și panoul nu pornește în 60 de secunde, revine automat la versiunea anterioară.
$ErrorActionPreference = "Continue"
$dir = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
$log = Join-Path $dir "data\restart.log"
function Log($m) { Add-Content -Path $log -Value ("{0}  {1}" -f (Get-Date -Format s), $m) -Encoding UTF8 }

function Stop-Panel {
    Stop-ScheduledTask -TaskName "ServerManager" -TaskPath "\" -ErrorAction SilentlyContinue
    # Atenție: python.exe din .venv e doar un lansator care pornește interpretorul de bază (alt folder) cu aceeași
    # linie de comandă, deci căutăm după comandă, nu după folderul executabilului (altfel procesul real rămâne pornit).
    # eSurvey AI Hub și eSurvey Dosare pornesc tot cu „-m app.main”, din dosarele lor: oprim doar procesele acestui panou,
    # recunoscute după calea lui din comandă, plus copiii lor.
    $all = @(Get-CimInstance Win32_Process -Filter "Name='python.exe' OR Name='pythonw.exe'" |
        Where-Object { $_.CommandLine -match '-m\s+app\.(main|supervisor)\b' })
    $root = $dir.TrimEnd('\') + '\'
    $mine = @($all | Where-Object { $_.CommandLine.IndexOf($root, [StringComparison]::OrdinalIgnoreCase) -ge 0 } | ForEach-Object { $_.ProcessId })
    do {
        $kids = @($all | Where-Object { $mine -contains $_.ParentProcessId -and $mine -notcontains $_.ProcessId } | ForEach-Object { $_.ProcessId })
        $mine += $kids
    } while ($kids.Count)
    $mine | ForEach-Object { Stop-Process -Id $_ -Force -ErrorAction SilentlyContinue }
    Start-Sleep -Seconds 2
}
function Wait-Panel {
    $port = 8443
    try { $port = [int]((Get-Content (Join-Path $dir "data\config.json") -Raw | ConvertFrom-Json).port) } catch {}
    for ($i = 0; $i -lt 30; $i++) {
        Start-Sleep -Seconds 2
        try { $c = New-Object Net.Sockets.TcpClient; $c.Connect("127.0.0.1", $port); $c.Close(); return $true } catch {}
    }
    return $false
}

Start-Sleep -Seconds 2   # lasă panoul să trimită răspunsul către browser
Log "Repornesc managerul"
Stop-Panel
# Instalările vechi pornesc direct app.main: trecem sarcina pe supraveghetor (repornire automată la cădere).
# Se face aici, cu panoul oprit — modificarea unei sarcini în timp ce rulează o oprește.
$t = Get-ScheduledTask -TaskName "ServerManager" -TaskPath "\" -ErrorAction SilentlyContinue
if ($t -and $t.Actions[0].Arguments -eq "-m app.main") {
    $a = New-ScheduledTaskAction -Execute $t.Actions[0].Execute -Argument "-m app.supervisor" -WorkingDirectory $t.Actions[0].WorkingDirectory
    Set-ScheduledTask -TaskName "ServerManager" -TaskPath "\" -Action $a | Out-Null
    Log "Sarcina ServerManager trecută pe supraveghetor"
}
Start-ScheduledTask -TaskName "ServerManager" -TaskPath "\"

$pendingFile = Join-Path $dir "data\update_pending.json"
if (Test-Path $pendingFile) {
    $p = Get-Content $pendingFile -Raw | ConvertFrom-Json
    if (Wait-Panel) {
        Log ("Actualizare reușită: {0} -> {1}" -f $p.from, $p.to)
        Remove-Item $pendingFile -Force
    } else {
        Log ("Versiunea {0} nu a pornit. Revin la {1}." -f $p.to, $p.from)
        Stop-Panel
        foreach ($d in @("app", "static", "tools")) {
            if (Test-Path (Join-Path $dir $d)) { Remove-Item (Join-Path $dir $d) -Recurse -Force -ErrorAction SilentlyContinue }
        }
        Expand-Archive -Path $p.backup -DestinationPath $dir -Force
        # dacă actualizarea a schimbat și pachetele Python, le refacem pe cele ale versiunii anterioare
        if ($p.freeze -and (Test-Path $p.freeze)) {
            $vpy = Join-Path $dir ".venv\Scripts\python.exe"
            if (Test-Path $vpy) {
                & $vpy -m pip install -q --disable-pip-version-check -r $p.freeze 2>&1 | Out-Null
                Log ("Pachete Python refăcute din {0} (cod {1})" -f $p.freeze, $LASTEXITCODE)
            }
        }
        Remove-Item $pendingFile -Force
        $r = @{ status = "rolled_back"; from = $p.from; to = $p.to; time = (Get-Date -Format s); error = "Versiunea nouă nu a pornit în 60 de secunde; s-a revenit automat la cea anterioară." }
        [IO.File]::WriteAllText((Join-Path $dir "data\update_result.json"), ($r | ConvertTo-Json -Compress), (New-Object Text.UTF8Encoding($false)))
        Start-ScheduledTask -TaskName "ServerManager" -TaskPath "\"
        if (Wait-Panel) { Log "Revenire reușită" } else { Log "ATENȚIE: nici versiunea anterioară nu pornește" }
    }
}
