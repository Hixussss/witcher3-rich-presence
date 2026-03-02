"""
discord/rpc_client.py — DiscordRPCManager
==========================================
Wraps pypresence.Presence to provide:
  - Safe connect / disconnect / reconnect.
  - Formatted presence updates from game data.
  - Automatic recovery on pipe errors.

DISCORD DEVELOPER PORTAL SETUP
================================
  1. Go to https://discord.com/developers/applications
  2. Create a new application — give it a name like "The Witcher 3".
  3. Copy the "Application ID" into config.py → DISCORD_CLIENT_ID.
  4. In the "Rich Presence" → "Art Assets" tab, upload images with these keys:

     LARGE IMAGES (one per region — use as large_image):
       • witcher3_logo   — default / fallback (game logo or wolf medallion)
       • white_orchard   — area 4  (White Orchard)
       • velen           — area 9  (Velen)
       • velen           — area 1  (No Man's Land / Novigrad — même map que Velen)
       • skellige        — area 2  (Skellige)
       • kaer_morhen     — area 3  (Kaer Morhen)
       • wyzima          — area 5  (Wyzima)
       • isle_of_mysts   — area 6  (Isle of Mysts)
       • the_spiral      — area 7  (The Spiral)
       • toussaint       — area 11 (Toussaint — Blood and Wine)

     SMALL IMAGE (always shown in corner):
       • geralt_icon     — Geralt portrait or wolf-head icon (optional)
"""

import logging
import time
from typing import Optional

from pypresence import Presence, InvalidID, PyPresenceException

log = logging.getLogger(__name__)


class DiscordRPCManager:
    """
    Manages a single pypresence.Presence connection.

    Thread-safety: not thread-safe; intended for single-threaded main loop.
    """

    # Maps EAreaName int → Discord Art Asset key (must match what you uploaded).
    _AREA_IMAGE: dict[int, str] = {
        1:  "velen",
        2:  "skellige",
        3:  "kaer_morhen",
        4:  "white_orchard",
        5:  "wyzima",
        6:  "isle_of_mysts",
        7:  "the_spiral",
        9:  "velen",
        11: "toussaint",
    }
    _DEFAULT_IMAGE = "witcher3_logo"

    def __init__(self, client_id: str) -> None:
        self._client_id = client_id
        self._rpc: Optional[Presence] = None
        self._connected = False
        # Session start time (unix epoch) — shown as "elapsed" in Discord.
        self._session_start: int = int(time.time())

    # ------------------------------------------------------------------
    # Connection lifecycle
    # ------------------------------------------------------------------

    def connect(self) -> bool:
        """
        Open the Discord IPC pipe and handshake.
        Returns True on success, False if Discord is not running or
        the client_id is wrong.
        """
        try:
            self._rpc = Presence(self._client_id)
            self._rpc.connect()
            self._connected = True
            self._session_start = int(time.time())
            log.info("Connected to Discord RPC.")
            return True

        except InvalidID:
            log.error(
                "Discord RPC: invalid client_id '%s' — "
                "check DISCORD_CLIENT_ID in config.py.",
                self._client_id,
            )
        except (ConnectionRefusedError, FileNotFoundError):
            log.warning(
                "Discord RPC: could not reach Discord — "
                "is Discord running?"
            )
        except PyPresenceException as exc:
            log.warning("Discord RPC connect failed: %s", exc)
        except Exception as exc:
            log.error("Discord RPC unexpected error: %s", exc)

        self._connected = False
        self._rpc = None
        return False

    def disconnect(self) -> None:
        """Close the IPC pipe gracefully."""
        if self._rpc is not None:
            try:
                self._rpc.close()
            except Exception:
                pass
        self._rpc = None
        self._connected = False
        log.info("Disconnected from Discord RPC.")

    def reconnect(self) -> bool:
        """Disconnect then reconnect (e.g. after a pipe error)."""
        self.disconnect()
        return self.connect()

    # ------------------------------------------------------------------
    # Presence updates
    # ------------------------------------------------------------------

    def update_presence(
        self,
        region: str,
        level: Optional[int],
        difficulty: Optional[str],
        area_id: Optional[int] = None,
    ) -> bool:
        """
        Push a rich presence update to Discord.

        Layout:
          ┌──────────────────────────────────────┐
          │  [large image]  Exploring Velen       │  ← details
          │                 Level 32 · Death March│  ← state
          │                 01:23 elapsed         │
          └──────────────────────────────────────┘

        Returns True if the update was accepted, False on pipe error.
        """
        if not self._connected or self._rpc is None:
            return False

        # --- Details line (first row) ---
        details = f"Exploring {region}"

        # --- State line (second row) ---
        parts: list[str] = []
        if level is not None:
            parts.append(f"Level {level}")
        if difficulty is not None:
            parts.append(difficulty)
        state = " · ".join(parts) if parts else "In Game"

        large_image = self._AREA_IMAGE.get(area_id, self._DEFAULT_IMAGE) if area_id is not None else self._DEFAULT_IMAGE

        try:
            self._rpc.update(
                details=details,
                state=state,
                start=self._session_start,
                large_image=large_image,
                large_text=region,
                small_image="geralt_icon",
                small_text=difficulty or "Playing",
            )
            log.debug("Presence: %s | %s", details, state)
            return True

        except PyPresenceException as exc:
            log.warning("Presence update failed: %s", exc)
            self._connected = False
            return False

        except Exception as exc:
            log.error("Presence update unexpected error: %s", exc)
            self._connected = False
            return False

    def clear_presence(self) -> None:
        """Remove the current activity (shown as nothing in Discord)."""
        if self._connected and self._rpc is not None:
            try:
                self._rpc.clear()
            except Exception:
                pass

    # ------------------------------------------------------------------
    # State query
    # ------------------------------------------------------------------

    @property
    def is_connected(self) -> bool:
        return self._connected
