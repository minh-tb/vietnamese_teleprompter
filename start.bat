@echo off
setlocal
cd /d "%~dp0"

set "NEED_SETUP=0"
if not exist ".venv\Scripts\python.exe" set "NEED_SETUP=1"
if not exist "models\vi-streaming-zipformer\encoder.onnx" set "NEED_SETUP=1"
if not exist "models\vi-streaming-zipformer\decoder.onnx" set "NEED_SETUP=1"
if not exist "models\vi-streaming-zipformer\joiner.onnx" set "NEED_SETUP=1"
if not exist "models\vi-streaming-zipformer\tokens.txt" set "NEED_SETUP=1"

if "%NEED_SETUP%"=="1" (
    echo [INFO] First-time setup required. Running setup.bat ...
    call "%~dp0setup.bat"
    if errorlevel 1 (
        echo [ERROR] Setup failed. Cannot start teleprompter.
        exit /b 1
    )
)

echo [INFO] Starting Vietnamese Offline Teleprompter ...
".venv\Scripts\python.exe" -m backend.main %*
