@echo off
setlocal EnableExtensions
title OMNIS X
set "PYTHONUTF8=1"
set "PIP_DISABLE_PIP_VERSION_CHECK=1"
cd /d "%~dp0"

echo.
echo   OMNIS X - Omnis Intelligence ^& Investigation System
echo   ----------------------------------------------------
echo.

REM ---- 1. Make sure the ZIP was extracted (running from inside a ZIP only extracts this one file)
if not exist "backend\requirements.txt" goto :notextracted
if not exist "backend\app\main.py" goto :notextracted

REM ---- 2. Find Python 3.10+ (py launcher first; ignores the Microsoft Store placeholder)
set "PY="
py -3 -c "import sys; sys.exit(0 if sys.version_info >= (3,10) else 1)" >nul 2>nul && set "PY=py -3"
if defined PY goto :havepy
python -c "import sys; sys.exit(0 if sys.version_info >= (3,10) else 1)" >nul 2>nul && set "PY=python"
if defined PY goto :havepy
python3 -c "import sys; sys.exit(0 if sys.version_info >= (3,10) else 1)" >nul 2>nul && set "PY=python3"
if defined PY goto :havepy
goto :nopython

:havepy
%PY% -c "import platform; print('[OMNIS X] Using Python', platform.python_version(), platform.architecture()[0])"

REM ---- 3. Private environment in backend\.venv (recreated if broken)
cd /d "%~dp0backend"
if not exist ".venv\Scripts\python.exe" goto :makevenv
".venv\Scripts\python.exe" -c "import sys" >nul 2>nul
if not errorlevel 1 goto :havevenv
echo [OMNIS X] Existing environment is broken - recreating it...
rmdir /s /q ".venv"
:makevenv
echo [OMNIS X] Creating a private Python environment in backend\.venv ...
%PY% -m venv .venv
if errorlevel 1 goto :venvfail
:havevenv
set "VPY=%CD%\.venv\Scripts\python.exe"

REM ---- 4. Packages
echo [OMNIS X] Installing required packages - the first run can take a few minutes...
"%VPY%" -m pip install --upgrade pip >nul 2>nul
"%VPY%" -m pip install -r requirements.txt
if errorlevel 1 goto :pipfail
echo [OMNIS X] Installing optional packages for QR codes and OCR...
"%VPY%" -m pip install -r requirements-optional.txt
if errorlevel 1 goto :optwarn
goto :optok
:optwarn
echo [OMNIS X] WARNING: optional packages did not install. OMNIS X will still run; QR decoding and OCR will show as unavailable.
:optok

REM ---- 5. Tesseract OCR program (optional)
where tesseract >nul 2>nul
if not errorlevel 1 goto :tessok
if exist "%ProgramFiles%\Tesseract-OCR\tesseract.exe" goto :tessok
if exist "%LOCALAPPDATA%\Programs\Tesseract-OCR\tesseract.exe" goto :tessok
echo [OMNIS X] Note: Tesseract OCR is not installed, so text inside screenshots cannot be read.
echo           Optional download: https://github.com/UB-Mannheim/tesseract/wiki
:tessok

REM ---- 6. Pick a free port
set "PORT=8000"
netstat -ano | findstr /r /c:":8000 .*LISTENING" >nul 2>nul
if errorlevel 1 goto :portok
set "PORT=8010"
echo [OMNIS X] Port 8000 is already in use - using port 8010 instead.
:portok

REM ---- 7. Start
echo.
echo [OMNIS X] Starting at http://localhost:%PORT%  - your browser will open in a few seconds.
echo           Keep this window open while you use OMNIS X. Press Ctrl+C here to stop it.
echo.
start "" /b cmd /c "ping -n 6 127.0.0.1 >nul & start "" http://localhost:%PORT%"
"%VPY%" -m uvicorn app.main:app --host 127.0.0.1 --port %PORT%
if errorlevel 1 goto :runfail
goto :end

:notextracted
echo [OMNIS X] The "backend" folder was not found next to run.bat.
echo           Windows lets you open a ZIP like a folder, but programs cannot run from inside it.
echo           Right-click omnis-x.zip, choose "Extract All...", open the extracted omnis-x folder,
echo           then double-click run.bat there.
goto :fail

:nopython
echo [OMNIS X] Python 3.10 or newer was not found.
echo           1. Download Python from https://www.python.org/downloads/
echo           2. In the installer, tick "Add python.exe to PATH", then click Install Now.
echo           3. Close this window and double-click run.bat again.
echo           Note: the "python" command that opens the Microsoft Store does not count.
goto :fail

:venvfail
echo [OMNIS X] Could not create the Python environment in backend\.venv.
echo           Install Python from python.org rather than the Microsoft Store, and make sure
echo           the omnis-x folder is not read-only, for example inside Program Files.
goto :fail

:pipfail
echo.
echo [OMNIS X] Installing the required packages failed - the error is shown above.
echo           Common fixes:
echo             - Check your internet connection, VPN or proxy, then run run.bat again.
echo             - Use 64-bit Python 3.11, 3.12 or 3.13 from python.org.
echo             - Delete the backend\.venv folder and run run.bat again.
goto :fail

:runfail
echo.
echo [OMNIS X] The server stopped with an error - the details are shown above.
echo           If it says the address is already in use, close the other program using port %PORT%.
goto :fail

:fail
echo.
pause
exit /b 1

:end
endlocal
