# Quick Start Guide

## Windows Setup (Easiest)

### Option 1: Use Setup Script (Recommended)
1. Double-click `SETUP.bat`
2. Wait for installation to complete
3. Run the server using the command provided at the end

### Option 2: Manual Setup
1. Open Command Prompt or PowerShell in this folder
2. Create virtual environment:
   ```
   python -m venv venv
   ```
3. Activate virtual environment:
   ```
   venv\Scripts\activate.bat
   ```
4. Install dependencies:
   ```
   pip install -r requirements.txt
   ```
5. Create `.env` file:
   ```
   copy .env.example .env
   ```
6. Edit `.env` with your configuration
7. Start server:
   ```
   python -m qwen_mcp_server
   ```

## macOS/Linux Setup

```bash
chmod +x setup.sh
./setup.sh
```

Then start the server:
```bash
source venv/bin/activate
python -m qwen_mcp_server
```

## Verify Installation

Once the server starts, you should see:
```
2026-04-14 12:34:56,789 - qwen_mcp_server - INFO - Initializing qwen-mcp-server v0.1.0
2026-04-14 12:34:56,790 - qwen_mcp_server - INFO - Server URL: http://localhost:3000
2026-04-14 12:34:56,791 - qwen_mcp_server - INFO - Available tools: 5
```

## Connect to Qwen Desktop

1. Open Qwen Desktop
2. Navigate to Settings → Integrations → Add MCP Server
3. Enter URL: `http://localhost:3000`
4. Click Connect

## Running Tests

```bash
pip install pytest pytest-asyncio
pytest tests/
```

## Troubleshooting

### "Python not found"
- Install Python 3.10+ from https://www.python.org/
- Make sure to check "Add Python to PATH" during installation

### Dependencies won't install
```bash
pip install --upgrade pip
pip install -r requirements.txt --force-reinstall
```

### Port already in use
Edit `.env` and change `MCP_SERVER_PORT` to a different port (e.g., 3001)

## Next Steps

1. Customize tools in `src/qwen_mcp_server/tools.py`
2. Add your trading strategies
3. Configure API credentials in `.env`
4. Test with your Qwen Desktop instance
