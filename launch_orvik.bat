@echo off
setlocal enabledelayedexpansion
title ORVIK Intelligence Launcher

cd /d "%~dp0"

echo ==================================================
echo   ORVIK Intelligence - Local DSA Server Launcher
echo ==================================================
echo.

REM 1. Locate Python executable
set "PY_CMD="
where python >nul 2>&1
if %errorlevel%==0 (
    set "PY_CMD=python"
) else (
    where py >nul 2>&1
    if !errorlevel!==0 (
        set "PY_CMD=py"
    )
)

if "%PY_CMD%"=="" (
    echo [ERROR] Python is not installed or not on PATH.
    echo Please install Python 3.10+ from https://www.python.org/downloads/
    echo and check "Add Python to PATH" during installation.
    pause
    exit /b 1
)

echo [OK] Using Python:
%PY_CMD% --version
echo.

REM 2. Check required packages (skip pip if already installed for offline launch)
%PY_CMD% -c "import fastapi, uvicorn, requests, bs4, multipart" >nul 2>&1
if %errorlevel% neq 0 (
    echo [INFO] Installing missing Python dependencies...
    %PY_CMD% -m pip install fastapi uvicorn requests beautifulsoup4 python-multipart
    if !errorlevel! neq 0 (
        echo [ERROR] Failed to install required packages. Check internet connection.
        pause
        exit /b 1
    )
) else (
    echo [OK] All required Python packages are installed.
)

REM 3. Ensure data directory exists
if not exist "data" mkdir "data"

REM 4. Open browser after short delay in background
echo.
echo [INFO] Starting ORVIK Intelligence at http://127.0.0.1:8000
echo [INFO] Press Ctrl+C in this window to stop the server.
echo.
start "" cmd /c "timeout /t 2 /nobreak >nul && start http://127.0.0.1:8000"

REM 5. Launch server
%PY_CMD% main.py

echo.
echo [INFO] Server stopped.
pause
