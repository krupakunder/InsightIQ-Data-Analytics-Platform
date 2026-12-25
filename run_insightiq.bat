@echo off
setlocal
cd /d "%~dp0"

set "URL=http://127.0.0.1:5000/login"
echo ========================================
echo         Starting InsightIQ
echo ========================================
echo Checking whether InsightIQ is already running...
powershell.exe -NoProfile -Command "$u='%URL%'; try { $r=Invoke-WebRequest -Uri $u -UseBasicParsing -TimeoutSec 2; if ($r.StatusCode -eq 200 -and $r.Content.Contains('InsightIQ')) { exit 0 } }; exit 1" >nul 2>nul
if not errorlevel 1 (
    echo InsightIQ is already running. Opening the existing application.
    start "" "%URL%"
    echo Close this window when you are done.
    pause
    exit /b 0
)

set "PYTHON_EXE="
set "PYTHON_ARGS="
if exist "%~dp0.venv\Scripts\python.exe" (
    set "PYTHON_EXE=%~dp0.venv\Scripts\python.exe"
    echo Using the project virtual environment.
) else (
    where py.exe >nul 2>nul
    if not errorlevel 1 (
        py.exe -3 --version >nul 2>nul
        if not errorlevel 1 (
            set "PYTHON_EXE=py.exe"
            set "PYTHON_ARGS=-3"
        )
    )
    if not defined PYTHON_EXE (
        where python.exe >nul 2>nul
        if not errorlevel 1 set "PYTHON_EXE=python.exe"
    )
)

if not defined PYTHON_EXE (
    echo ERROR: Python was not found.
    echo Install Python 3 and ensure it is available on PATH, or create the .venv folder.
    pause
    exit /b 1
)

echo Verifying the Python interpreter...
"%PYTHON_EXE%" %PYTHON_ARGS% --version
if errorlevel 1 (
    echo ERROR: The selected Python interpreter could not start.
    pause
    exit /b 1
)

if not exist "%~dp0app.py" (
    echo ERROR: The Flask entry point app.py was not found in:
    echo %~dp0
    pause
    exit /b 1
)

echo Checking required Python packages...
"%PYTHON_EXE%" %PYTHON_ARGS% -c "import flask, werkzeug, pandas, numpy, sklearn, plotly, kaleido, reportlab, openpyxl, xlrd" >nul 2>nul
if errorlevel 1 (
    echo ERROR: One or more required Python packages are missing.
    echo No packages were installed or upgraded automatically.
    echo In PowerShell, run: python -m pip install -r requirements.txt
    echo Then double-click this launcher again.
    pause
    exit /b 1
)

if exist "%ProgramFiles%\Google\Chrome\Application\chrome.exe" set "BROWSER_PATH=%ProgramFiles%\Google\Chrome\Application\chrome.exe"
if not defined BROWSER_PATH if exist "%ProgramFiles(x86)%\Google\Chrome\Application\chrome.exe" set "BROWSER_PATH=%ProgramFiles(x86)%\Google\Chrome\Application\chrome.exe"
if not defined BROWSER_PATH if exist "%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe" set "BROWSER_PATH=%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe"
if defined BROWSER_PATH (
    echo Using browser for chart PDF export: %BROWSER_PATH%
) else (
    echo WARNING: Chrome or Chromium was not found. Chart images in dashboard PDFs may not export.
)

echo Starting the Flask application at http://127.0.0.1:5000
echo The terminal will remain open while InsightIQ is running.
start "" /b powershell.exe -NoProfile -WindowStyle Hidden -Command "$u='%URL%'; for ($i=0; $i -lt 30; $i++) { try { $r=Invoke-WebRequest -Uri $u -UseBasicParsing -TimeoutSec 1; if ($r.StatusCode -eq 200 -and $r.Content.Contains('InsightIQ')) { Start-Process $u; exit 0 } } catch { }; Start-Sleep -Milliseconds 500 }; exit 1"
"%PYTHON_EXE%" %PYTHON_ARGS% "%~dp0app.py"
if errorlevel 1 (
    echo ERROR: InsightIQ stopped with an error. Review the message above.
) else (
    echo InsightIQ has stopped.
)
pause
