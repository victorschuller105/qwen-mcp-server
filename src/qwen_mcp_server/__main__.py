"""Module entry point"""

import sys
import asyncio
from pathlib import Path

# Add src directory to path for development
src_dir = Path(__file__).parent.parent.parent / "src"
if src_dir.exists():
    sys.path.insert(0, str(src_dir))

from qwen_mcp_server.server import main

if __name__ == "__main__":
    asyncio.run(main())
