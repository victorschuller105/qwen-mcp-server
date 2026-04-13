@echo off
REM Start Qwen MCP Server

cd /d "%~dp0"

echo ================================
echo Starting Qwen MCP Server
echo ================================
echo.

REM Activate virtual environment
call venv\Scripts\activate.bat

if errorlevel 1 (
    echo ERROR: Failed to activate virtual environment
    pause
    exit /b 1
)

echo Virtual environment activated

REM Create .env if it doesn't exist
if not exist .env (
    copy .env.example .env
    echo .env file created - please configure it
)

echo.
echo Starting server...
echo Server will run on http://localhost:3000
echo Press Ctrl+C to stop the server
echo.

REM Start the server
python -m qwen_mcp_server

pause
