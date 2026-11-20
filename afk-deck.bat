@echo off
rem Starts AFK Deck detached and hidden (closing this window never stops it) and opens its page.
rem If it is already up, this only opens the page. Another settings file: afk-deck.bat <file>
setlocal
set "HERE=%~dp0"
powershell -NoProfile -Command "try { (New-Object Net.Sockets.TcpClient('127.0.0.1', 8766)).Close(); exit 0 } catch { exit 1 }" >nul 2>&1 && goto open
if not exist "%HERE%python\pythonw.exe" (
  echo python\ is missing: run  powershell -NoProfile -ExecutionPolicy Bypass -File make-python.ps1
  exit /b 1
)
start "" /b "%HERE%python\pythonw.exe" -B -m deck %*
powershell -NoProfile -Command "for ($i = 0; $i -lt 40; $i++) { try { (New-Object Net.Sockets.TcpClient('127.0.0.1', 8766)).Close(); exit 0 } catch { Start-Sleep -Milliseconds 250 } }; exit 1"
if errorlevel 1 (
  echo AFK Deck did not start: see runs\program.log
  exit /b 1
)
:open
start "" http://127.0.0.1:8766
