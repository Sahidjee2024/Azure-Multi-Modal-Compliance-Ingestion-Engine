"""
Configuration module for the Compliance Engine.

This module provides centralized configuration and logging setup.

Usage:
    from config import settings, setup_logging, get_logger
    
    # Setup logging at application startup
    setup_logging()
    
    # Access settings
    if settings.is_production:
        ...
    
    # Get a logger
    log = get_logger(__name__)
"""

from config.logging import (
    bind_context,
    clear_context,
    get_logger,
    setup_logging,
)
from config.settings import Settings, settings

__all__ = [
    # Settings
    "Settings",
    "settings",
    # Logging
    "setup_logging",
    "get_logger",
    "bind_context",
    "clear_context",
]
