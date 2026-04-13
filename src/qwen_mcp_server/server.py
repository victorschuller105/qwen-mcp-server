"""Main MCP Server Implementation with HTTP API"""

import asyncio
import json
import logging
from typing import Any, Dict, Optional

from starlette.applications import Starlette
from starlette.responses import JSONResponse
from starlette.routing import Route, WebSocketRoute
from starlette.middleware import Middleware
from starlette.middleware.cors import CORSMiddleware

from qwen_mcp_server.config import Settings, setup_logging
from qwen_mcp_server.tools import ToolRegistry, ToolExecutor


class MCPServer:
    """Model Context Protocol Server with HTTP API"""

    def __init__(self, settings: Optional[Settings] = None):
        self.settings = settings or Settings()
        self.logger = setup_logging(self.settings.log_level)
        self.tool_registry = ToolRegistry()
        self.tool_executor = ToolExecutor(self.tool_registry)
        self.running = False
        self.app = self._create_app()

    def _create_app(self):
        """Create Starlette ASGI app with MCP endpoints"""
        
        # CORS middleware
        middleware = [
            Middleware(
                CORSMiddleware,
                allow_origins=["*"],
                allow_credentials=True,
                allow_methods=["*"],
                allow_headers=["*"],
            )
        ]

        routes = [
            Route("/", endpoint=self.health, methods=["GET", "POST"]),
            Route("/mcp/info", endpoint=self.info, methods=["GET"]),
            Route("/mcp/tools", endpoint=self.list_tools, methods=["GET"]),
            Route("/mcp/execute", endpoint=self.execute_tool, methods=["POST"]),
            WebSocketRoute("/mcp/sse", endpoint=self.sse_endpoint),
        ]

        return Starlette(routes=routes, middleware=middleware)

    async def health(self, request):
        """Health check endpoint or root POST entrypoint"""
        if request.method == "POST":
            return await self.execute_tool(request)
        return JSONResponse({"status": "ok"})

    async def info(self, request):
        """Get server info"""
        return JSONResponse(self.get_server_info())

    async def list_tools(self, request):
        """List available tools"""
        return JSONResponse({
            "tools": [
                {
                    "name": tool.name,
                    "description": tool.description,
                    "inputSchema": tool.input_schema
                }
                for tool in self.tool_registry.list_tools()
            ]
        })

    async def execute_tool(self, request):
        """Execute a tool"""
        try:
            data = await request.json()
            tool_name = data.get("tool")
            params = data.get("params", {})
            
            result = await self.tool_executor.execute(tool_name, params)
            return JSONResponse({"result": result})
        except Exception as e:
            return JSONResponse({"error": str(e)}, status_code=400)

    async def sse_endpoint(self, websocket):
        """WebSocket endpoint for Server-Sent Events"""
        await websocket.accept()
        try:
            while True:
                await asyncio.sleep(30)
                await websocket.send_json({"type": "ping"})
        except Exception:
            pass
        finally:
            await websocket.close()

    async def initialize(self):
        """Initialize server"""
        self.logger.info(
            f"Initializing {self.settings.mcp_server_name} "
            f"v{self.settings.mcp_server_version}"
        )
        self.logger.info(f"Server URL: {self.settings.server_url}")
        self.logger.info(f"Available tools: {len(self.tool_registry.list_tools())}")

    async def start(self):
        """Start the HTTP MCP server"""
        await self.initialize()
        self.running = True
        self.logger.info(f"Server started on {self.settings.server_url}")
        
        # Use uvicorn for HTTP
        import uvicorn
        config = uvicorn.Config(
            self.app,
            host=self.settings.mcp_server_host,
            port=self.settings.mcp_server_port,
            log_level=self.settings.log_level.lower()
        )
        server = uvicorn.Server(config)
        await server.serve()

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
