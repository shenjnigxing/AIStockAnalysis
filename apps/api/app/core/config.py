"""Compatibility shim.

Configuration now lives in stock_config, which is the only package allowed to
read the environment. This module stays so that existing imports keep working.
"""

from stock_config.settings import Settings, get_settings, reload_settings, settings

__all__ = ["Settings", "get_settings", "reload_settings", "settings"]
