"""Configuration management for Qwen MCP Server"""

import logging
from pathlib import Path
from typing import Optional

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings with environment variable support"""

    model_config = SettingsConfigDict(
        env_file=".env", 
        env_file_encoding="utf-8",
        case_sensitive=False
    )

    # Server Configuration
    mcp_server_name: str = "qwen-mcp-server"
    mcp_server_version: str = "0.1.0"
    mcp_server_port: int = 3000
    mcp_server_host: str = "localhost"

    # API Configuration
    qwen_api_key: Optional[str] = None
    
    # Logging
    log_level: str = "INFO"

    # Trading Configuration
    trading_api_key: Optional[str] = None
    trading_api_secret: Optional[str] = None

    @property
    def server_url(self) -> str:
        """Get full server URL"""
        return f"http://{self.mcp_server_host}:{self.mcp_server_port}"


def get_settings() -> Settings:
    """Get application settings instance"""
    return Settings()


def setup_logging(level: str = "INFO") -> logging.Logger:
    """Setup application logging"""
    logger = logging.getLogger("qwen_mcp_server")
    logger.setLevel(getattr(logging, level.upper(), logging.INFO))
    
    handler = logging.StreamHandler()
    formatter = logging.Formatter(
        "%(asctime)s - %(name)s - %(levelname)s - %(message)s"
    )
    handler.setFormatter(formatter)
    
    if not logger.handlers:
        logger.addHandler(handler)
    
    return logger
