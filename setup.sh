#!/bin/bash

# Quick setup script for Qwen MCP Server on macOS/Linux

echo "================================"
echo "Qwen MCP Server Setup"
echo "================================"
echo

# Check if Python is installed
if ! command -v python3 &> /dev/null; then
    echo "ERROR: Python3 is not installed"
    echo "Please install Python 3.10+ using:"
    echo "  - macOS: brew install python@3.11"
    echo "  - Linux: apt-get install python3.11"
    exit 1
fi

echo "[1/5] Python found:"
python3 --version
echo

# Create virtual environment
echo "[2/5] Creating virtual environment..."
if [ -d "venv" ]; then
    echo "Virtual environment already exists"
else
    python3 -m venv venv
    echo "Virtual environment created"
fi
echo

# Activate virtual environment
echo "[3/5] Activating virtual environment..."
source venv/bin/activate
echo

# Install dependencies
echo "[4/5] Installing dependencies..."
pip install -r requirements.txt
echo

# Setup .env file
echo "[5/5] Setting up configuration..."
if [ ! -f ".env" ]; then
    cp .env.example .env
    echo ".env file created. Please edit it with your configuration"
else
    echo ".env file already exists"
fi
echo

echo "Setup complete!"
echo
echo "To start the server, run:"
echo "  source venv/bin/activate"
echo "  python -m qwen_mcp_server"
echo
