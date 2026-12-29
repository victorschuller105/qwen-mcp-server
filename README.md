> **Weitere App in diesem Repository:** [voicectl](voicectl/README.md) steuert Windows per deutscher Sprache.

# Qwen MCP Server

A Model Context Protocol (MCP) server for Qwen desktop integration. This server provides tools and resources that Qwen can use for trading strategies and data analysis.

## Setup

### Prerequisites
- Python 3.10+
- pip (Python package manager)

### Installation

1. Clone or navigate to this directory:
```bash
cd qwen-mcp-server
```

2. Create a virtual environment:
```bash
python -m venv venv
```

3. Activate the virtual environment:
```bash
# Windows
venv\Scripts\activate

# macOS/Linux
source venv/bin/activate
```

4. Install dependencies:
```bash
pip install -r requirements.txt
```

### Configuration

Copy `.env.example` to `.env` and configure:
```bash
copy .env.example .env
```

Edit `.env` with your settings:
```
QWEN_API_KEY=your_api_key_here
MCP_SERVER_PORT=3000
LOG_LEVEL=INFO
```

### Running the Server

```bash
python -m qwen_mcp_server
```

The server will start on the configured port and display connection information.

### Integration with Qwen Desktop

To connect this MCP server to Qwen Desktop:
1. Open Qwen Desktop
2. Go to Settings → Integrations
3. Add MCP Server with URL: `http://localhost:3000`

## Available Tools

### Trading Tools
- `get_trading_strategies` - Retrieve available trading strategies
- `analyze_market_data` - Analyze market conditions
- `execute_trade` - Execute a trade

### Data Tools
- `fetch_market_data` - Get current market data
- `compute_indicators` - Calculate technical indicators

## Development

```bash
# Run tests
pytest

# Run with debug logging
LOGLEVEL=DEBUG python -m qwen_mcp_server
```

## Architecture

```
qwen-mcp-server/
├── src/
│   └── qwen_mcp_server/
│       ├── __init__.py
│       ├── server.py          # Main MCP server
│       ├── tools.py           # Tool definitions
│       ├── resources.py       # Resource definitions
│       └── config.py          # Configuration
├── tests/
├── requirements.txt
├── .env.example
└── README.md
```
=======
# qwen-mcp-server
Model Context Protocol (MCP) server for Qwen desktop integration with trading tools
>>>>>>> ea8bd488629b40b8303342c2add5df2a30a1640d
