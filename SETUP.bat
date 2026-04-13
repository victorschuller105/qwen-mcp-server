@echo off
REM Quick setup script for Qwen MCP Server on Windows

echo ================================
echo Qwen MCP Server Setup
echo ================================
echo.

REM Check if Python is installed
python --version >nul 2>&1
if errorlevel 1 (
    echo ERROR: Python is not installed or not in PATH
    echo Please install Python 3.10+ from https://www.python.org/
    pause
    exit /b 1
)

echo [1/5] Python found:
python --version
echo.

REM Create virtual environment
echo [2/5] Creating virtual environment...
if exist venv (
    echo Virtual environment already exists
) else (
    python -m venv venv
    echo Virtual environment created
)
echo.

REM Activate virtual environment
echo [3/5] Activating virtual environment...
call venv\Scripts\activate.bat
echo.

REM Install dependencies
echo [4/5] Installing dependencies...
pip install -r requirements.txt
echo.

REM Setup .env file
echo [5/5] Setting up configuration...
if not exist .env (
    copy .env.example .env
    echo .env file created. Please edit it with your configuration
) else (
    echo .env file already exists
)
echo.

echo Setup complete!
echo.
echo To start the server, run:
echo   venv\Scripts\activate.bat
echo   python -m qwen_mcp_server
echo.
pause
