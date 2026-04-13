"""Test MCP Server"""

import asyncio
import pytest
from qwen_mcp_server.server import MCPServer
from qwen_mcp_server.config import Settings
from qwen_mcp_server.tools import ToolRegistry


def test_tool_registry():
    """Test tool registry"""
    registry = ToolRegistry()
    tools = registry.list_tools()
    
    assert len(tools) == 5
    assert registry.get_tool("get_trading_strategies") is not None
    assert registry.get_tool("analyze_market_data") is not None


@pytest.mark.asyncio
async def test_tool_execution():
    """Test tool execution"""
    server = MCPServer()
    
    # Test get_trading_strategies
    result = await server.handle_tool_call("get_trading_strategies", {})
    assert "strategies" in result
    
    # Test fetch_market_data
    result = await server.handle_tool_call(
        "fetch_market_data",
        {"symbols": ["BTC/USDT"]}
    )
    assert "data" in result


def test_server_info():
    """Test server info"""
    server = MCPServer()
    info = server.get_server_info()
    
    assert info["name"] == "qwen-mcp-server"
    assert "version" in info
    assert info["tools_count"] == 5


def test_tools_json():
    """Test tools JSON export"""
    server = MCPServer()
    tools_json = server.get_tools_json()
    
    # Should be valid JSON
    import json
    tools_data = json.loads(tools_json)
    assert len(tools_data) == 5


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
