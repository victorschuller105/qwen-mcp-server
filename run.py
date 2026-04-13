#!/usr/bin/env python
"""Start Qwen MCP Server"""

import sys
from pathlib import Path

# Add src to path
sys.path.insert(0, str(Path(__file__).parent / "src"))

import asyncio
from qwen_mcp_server.server import main

if __name__ == "__main__":
    asyncio.run(main())
