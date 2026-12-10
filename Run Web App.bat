@echo off
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo Virtual environment not found at .venv\Scripts\python.exe
    echo Run this first from a terminal in this folder:
    echo     python -m venv .venv
    echo     .venv\Scripts\python.exe -m pip install -r requirements.txt
    pause
    exit /b 1
)

".venv\Scripts\python.exe" -c "import fastapi, uvicorn" 2>nul
if errorlevel 1 (
    echo Installing web-app Python packages...
    ".venv\Scripts\python.exe" -m pip install -r requirements.txt
    if errorlevel 1 (
        echo pip install failed.
        pause
        exit /b 1
    )
)

if not exist "web\dist\index.html" (
    where npm >nul 2>nul
    if errorlevel 1 (
        echo React build not found at web\dist and npm is not on PATH.
        echo Install Node.js, then run:
        echo     cd web
        echo     npm install
        echo     npm run build
        pause
        exit /b 1
    )
    echo Building the React UI...
    pushd web
    call npm install
    if errorlevel 1 (
        popd
        echo npm install failed.
        pause
        exit /b 1
    )
    call npm run build
    if errorlevel 1 (
        popd
        echo npm run build failed.
        pause
        exit /b 1
    )
    popd
)

echo Starting hospital testing UI at http://127.0.0.1:8000/
".venv\Scripts\python.exe" start_web.py

if errorlevel 1 (
    echo.
    echo The app exited with an error ^(see above^).
    pause
)
