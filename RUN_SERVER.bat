@echo off
REM Start Qwen MCP Server

cd /d "%~dp0"

echo ================================
echo Starting Qwen MCP Server
echo ================================
echo.

if not exist "venv\Scripts\python.exe" (
    echo ERROR: Virtual environment not found. Run SETUP.bat first.
    pause
    exit /b 1
)

if not exist ".env" (
    copy ".env.example" ".env"
    echo .env created - configure if needed
    echo.
)

echo Server: http://localhost:3000
echo Press Ctrl+C to stop
echo.

.\venv\Scripts\python.exe run.py

pause
