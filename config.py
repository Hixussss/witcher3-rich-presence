"""
config.py — Witcher 3 Discord Rich Presence Configuration
==========================================================
Source users: edit DISCORD_CLIENT_ID directly here.

Exe users: DISCORD_CLIENT_ID is read from config.ini (written by W3RP_Install.exe).
The config.ini sits next to the .exe files and looks like:
    [W3RP]
    discord_client_id = 1234567890123456789
"""

import configparser
import sys
from pathlib import Path

# ---------------------------------------------------------------------------
# Locate config.ini — next to the .exe when bundled, next to this file otherwise
# ---------------------------------------------------------------------------
_here     = Path(sys.executable).parent if hasattr(sys, "_MEIPASS") else Path(__file__).parent
_cfg_file = _here / "config.ini"

# ---------------------------------------------------------------------------
# Discord Application ID
# ---------------------------------------------------------------------------
DISCORD_CLIENT_ID = "YOUR_DISCORD_APPLICATION_CLIENT_ID"

if _cfg_file.exists():
    _parser = configparser.ConfigParser()
    _parser.read(_cfg_file, encoding="utf-8")
    DISCORD_CLIENT_ID = _parser.get("W3RP", "discord_client_id", fallback=DISCORD_CLIENT_ID)

# ---------------------------------------------------------------------------
# Process
# ---------------------------------------------------------------------------
PROCESS_NAME = "witcher3.exe"

# Presence update interval in seconds
UPDATE_INTERVAL = 5

# ---------------------------------------------------------------------------
# Logging level: "DEBUG" | "INFO" | "WARNING"
# ---------------------------------------------------------------------------
LOG_LEVEL = "INFO"
