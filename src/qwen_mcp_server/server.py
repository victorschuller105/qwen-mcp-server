"""Main MCP Server Implementation"""

import asyncio
import json
import logging
from typing import Any, Dict, Optional

from qwen_mcp_server.config import Settings, setup_logging
from qwen_mcp_server.tools import ToolRegistry, ToolExecutor


class MCPServer:
    """Model Context Protocol Server for Qwen"""

    def __init__(self, settings: Optional[Settings] = None):
        self.settings = settings or Settings()
        self.logger = setup_logging(self.settings.log_level)
        self.tool_registry = ToolRegistry()
        self.tool_executor = ToolExecutor(self.tool_registry)
        self.running = False

    async def initialize(self):
        """Initialize server"""
        self.logger.info(
            f"Initializing {self.settings.mcp_server_name} "
            f"v{self.settings.mcp_server_version}"
        )
        self.logger.info(f"Server URL: {self.settings.server_url}")
        self.logger.info(f"Available tools: {len(self.tool_registry.list_tools())}")

    async def start(self):
        """Start the MCP server"""
        await self.initialize()
        self.running = True
        self.logger.info(f"Server started on {self.settings.server_url}")
        
        # Keep server running
        try:
            while self.running:
                await asyncio.sleep(1)
        except KeyboardInterrupt:
            await self.stop()

    async def stop(self):
        """Stop the MCP server"""
        self.running = False
        self.logger.info("Server stopped")

    async def handle_tool_call(self, tool_name: str, params: Dict[str, Any]) -> Dict[str, Any]:
        """Handle a tool call"""
        self.logger.debug(f"Executing tool: {tool_name} with params: {params}")
        result = await self.tool_executor.execute(tool_name, params)
        self.logger.debug(f"Tool result: {result}")
        return result

    def get_server_info(self) -> Dict[str, Any]:
        """Get server information"""
        return {
            "name": self.settings.mcp_server_name,
            "version": self.settings.mcp_server_version,
            "url": self.settings.server_url,
            "tools_count": len(self.tool_registry.list_tools()),
            "tools": [
                {
                    "name": tool.name,
                    "description": tool.description
                }
                for tool in self.tool_registry.list_tools()
            ]
        }

    def get_tools_json(self) -> str:
        """Get tools as JSON"""
        return self.tool_registry.get_tools_json()


async def main():
    """Main entry point"""
    server = MCPServer()
    await server.start()


if __name__ == "__main__":
    asyncio.run(main())
