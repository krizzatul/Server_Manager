# Oprește și elimină pornirea automată și regula de firewall. Fișierele rămân pe disc.
$ErrorActionPreference = "SilentlyContinue"
Stop-ScheduledTask -TaskName "ServerManager" -TaskPath "\"
Unregister-ScheduledTask -TaskName "ServerManager" -TaskPath "\" -Confirm:$false
Unregister-ScheduledTask -TaskName "ServerManager-Restart" -Confirm:$false
Remove-NetFirewallRule -Name "ServerManager-Panel"
Write-Host "Server Manager a fost oprit și dezactivat. Poți șterge dosarul dacă vrei."
Stop-ScheduledTask -TaskName "ServerManager-Web"
Unregister-ScheduledTask -TaskName "ServerManager-Web" -Confirm:$false
Get-Process caddy | Stop-Process -Force
Remove-NetFirewallRule -Name "ServerManager-Web-HTTP","ServerManager-Web-HTTPS","ServerManager-Web-HTTP3"
Write-Host "Serverul web (site-ul) a fost oprit și dezactivat."
