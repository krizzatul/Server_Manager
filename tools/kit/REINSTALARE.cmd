@echo off
rem Pune la loc Server Manager pe un Windows reinstalat. Cere drepturi de Administrator.
powershell -NoProfile -ExecutionPolicy Bypass -Command "Start-Process powershell -Verb RunAs -ArgumentList ('-NoProfile -NoExit -ExecutionPolicy Bypass -File ' + [char]34 + '%~dp0REINSTALARE.ps1' + [char]34)"
