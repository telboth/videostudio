@echo off
rem Starts Videostudio in the browser. Close this window to stop it.
chcp 65001 >nul
cd /d "%~dp0"

rem Is it running already? 0 = port is free, 1 = an earlier Videostudio, 2 = another program
powershell -NoProfile -Command "$p = Get-NetTCPConnection -LocalPort 8510 -State Listen -ErrorAction SilentlyContinue | Select-Object -First 1 -ExpandProperty OwningProcess; if (-not $p) { exit 0 }; $c = (Get-CimInstance Win32_Process -Filter ('ProcessId=' + $p)).CommandLine; if ($c -like '*streamlit*app.py*') { exit 1 }; exit 2"
if errorlevel 2 goto other
if errorlevel 1 goto running

:run
studio\Scripts\python.exe -m streamlit run app.py --server.address localhost --server.port 8510 --server.showEmailPrompt false --browser.gatherUsageStats false --server.fileWatcherType none --client.toolbarMode viewer
pause
exit /b

:running
echo Videostudio kjører allerede. En jobb som er i gang, blir avbrutt hvis du starter på nytt.
choice /c JN /m "Starte på nytt? J = ja, N = nei, bare åpne siden"
if errorlevel 2 goto show
powershell -NoProfile -Command "Get-NetTCPConnection -LocalPort 8510 -State Listen -ErrorAction SilentlyContinue | Select-Object -ExpandProperty OwningProcess -Unique | ForEach-Object { taskkill /PID $_ /T /F }"
timeout /t 2 /nobreak >nul
goto run

:show
start "" http://localhost:8510
exit /b

:other
echo Et annet program bruker port 8510. Lukk det og prøv igjen.
pause
