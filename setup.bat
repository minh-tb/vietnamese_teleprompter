@echo off
setlocal EnableDelayedExpansion
cd /d "%~dp0"

echo ============================================================
echo   Vietnamese Offline Teleprompter - Portable Setup
echo ============================================================

set "PYTHON_EXE="

:: 1. Prefer Windows Python Launcher (py -3), skipping MSYS2/MinGW builds
where py >nul 2>&1
if not errorlevel 1 (
    for /f "usebackq delims=" %%I in (`py -3 -c "import sys; v=sys.version.lower(); p=sys.executable.lower(); assert sys.version_info >= (3,10) and 'mingw' not in v and 'msys' not in p; print(sys.executable)" 2^>nul`) do (
        set "PYTHON_EXE=%%I"
    )
)

:: 2. Fallback: scan PATH python executables, skipping MSYS2/MinGW/Cygwin/WindowsApps stubs
if not defined PYTHON_EXE (
    for /f "delims=" %%P in ('where python 2^>nul') do (
        if not defined PYTHON_EXE (
            echo "%%P" | findstr /i "msys mingw cygwin WindowsApps" >nul
            if errorlevel 1 (
                "%%P" -c "import sys; assert sys.version_info >= (3,10) and 'mingw' not in sys.version.lower(); print(sys.executable)" >nul 2>&1
                if not errorlevel 1 set "PYTHON_EXE=%%P"
            )
        )
    )
)

:: 3. Last-resort fallback: standard per-user/system Python install directories
if not defined PYTHON_EXE (
    for /d %%D in ("%LOCALAPPDATA%\Python\pythoncore-*" "%LOCALAPPDATA%\Programs\Python\Python3*" "%ProgramFiles%\Python3*") do (
        if not defined PYTHON_EXE if exist "%%~D\python.exe" (
            "%%~D\python.exe" -c "import sys; assert sys.version_info >= (3,10) and 'mingw' not in sys.version.lower()" >nul 2>&1
            if not errorlevel 1 set "PYTHON_EXE=%%~D\python.exe"
        )
    )
)

if not defined PYTHON_EXE (
    echo [ERROR] Could not locate native 64-bit Windows CPython ^(3.10+^).
    echo Please install Python from https://www.python.org/downloads/ and re-run setup.bat.
    exit /b 1
)

echo [INFO] Using Python: "!PYTHON_EXE!"

if not exist ".venv\Scripts\python.exe" (
    echo [INFO] Creating virtual environment in .venv ...
    "!PYTHON_EXE!" -m venv .venv
    if errorlevel 1 (
        echo [ERROR] Failed to create .venv.
        exit /b 1
    )
)

echo [INFO] Installing dependencies from requirements.txt ...
".venv\Scripts\python.exe" -m pip install --upgrade pip
if errorlevel 1 (
    echo [ERROR] Failed to upgrade pip.
    exit /b 1
)
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 (
    echo [ERROR] Failed to install Python dependencies.
    exit /b 1
)

echo [INFO] Downloading and verifying offline Vietnamese Zipformer model ...
".venv\Scripts\python.exe" scripts\download_model.py
if errorlevel 1 (
    echo [ERROR] Failed to download or verify the ASR model.
    exit /b 1
)

echo.
echo [SUCCESS] Setup complete! Run start.bat anytime ^(100%% offline^).
exit /b 0
