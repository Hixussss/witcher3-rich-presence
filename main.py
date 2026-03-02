"""
main.py — Witcher 3 Discord Rich Presence
==========================================
Runs as a system-tray application — no visible terminal.

  • An icon appears in the Windows notification area (bottom-right).
  • Hovering shows: region | level · difficulty · time
  • Right-click → Quit to stop.

Data source: modRichPresence (WitcherScript) writes a memory block tagged
with 0x57335250 ("W3RP"). Python scans for it once, then reads 5 int32
values every UPDATE_INTERVAL seconds.
"""

import logging
import sys
import threading
import time
from typing import Optional

import pystray
from PIL import Image, ImageDraw

import config
from core.memory import MemoryScanner, WitcherDataReader
from core.process import ProcessManager
from core.region_mapper import AreaNameMapper
from discord.rpc_client import DiscordRPCManager

DIFFICULTY_MAP: dict[int, str] = {
    1: "Just the Story",
    2: "Story and Sword",
    3: "Blood and Broken Bones",
    4: "Death March",
}


# ---------------------------------------------------------------------------
# Logging — always writes to file; stdout only if a console is attached
# ---------------------------------------------------------------------------

def _setup_logging() -> None:
    level = getattr(logging, config.LOG_LEVEL.upper(), logging.INFO)
    fmt   = "[%(asctime)s] %(levelname)-8s %(name)s: %(message)s"
    handlers: list[logging.Handler] = [
        logging.FileHandler("witcher_presence.log", encoding="utf-8"),
    ]
    try:
        if sys.stdout is not None:
            handlers.append(logging.StreamHandler(sys.stdout))
    except Exception:
        pass
    logging.basicConfig(level=level, format=fmt, datefmt="%H:%M:%S", handlers=handlers)


log = logging.getLogger("main")


# ---------------------------------------------------------------------------
# Tray icon — generated with Pillow (no external image file needed)
# ---------------------------------------------------------------------------

def _make_tray_icon() -> Image.Image:
    """64×64 circular 'W3' icon in Witcher gold-on-dark colours."""
    size = 64
    img  = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    # Dark background circle
    draw.ellipse([2, 2, size - 2, size - 2], fill=(28, 18, 8, 255))
    # Gold border
    draw.ellipse([2, 2, size - 2, size - 2], outline=(190, 145, 35, 255), width=3)

    # "W3" label — try bold system font, fall back to built-in
    try:
        from PIL import ImageFont
        font = ImageFont.truetype("arialbd.ttf", 22)
    except Exception:
        font = None
    draw.text((size // 2, size // 2), "W3",
              fill=(220, 170, 40, 255), anchor="mm", font=font)

    return img


# ---------------------------------------------------------------------------
# Polling loop — runs in a background daemon thread
# ---------------------------------------------------------------------------

def _polling_loop(stop_event: threading.Event, icon: pystray.Icon) -> None:
    proc_manager = ProcessManager(config.PROCESS_NAME)
    scanner      = MemoryScanner(proc_manager)
    reader       = WitcherDataReader(scanner)
    area_mapper  = AreaNameMapper()
    discord_rpc  = DiscordRPCManager(config.DISCORD_CLIENT_ID)

    game_was_running = False

    log.info("=" * 52)
    log.info("  Witcher 3 Discord Rich Presence")
    log.info("=" * 52)
    log.info("Process        : %s", config.PROCESS_NAME)
    log.info("Update interval: %ds", config.UPDATE_INTERVAL)

    try:
        while not stop_event.is_set():
            game_running = proc_manager.is_running()

            if game_running and not proc_manager.is_attached:
                log.info("Witcher 3 detected — attaching…")
                icon.title = "Witcher 3 detected — attaching…"
                if proc_manager.attach():
                    reader.invalidate_cache()
                    game_was_running = True
                else:
                    stop_event.wait(config.UPDATE_INTERVAL)
                    continue

            if game_was_running and not game_running:
                log.info("Witcher 3 closed — cleaning up.")
                proc_manager.detach()
                reader.invalidate_cache()
                discord_rpc.clear_presence()
                game_was_running = False
                icon.title = "Witcher 3 Rich Presence — waiting for game…"

            if not game_running:
                icon.title = "Witcher 3 Rich Presence — waiting for game…"
                log.debug("Waiting for %s…", config.PROCESS_NAME)
                stop_event.wait(config.UPDATE_INTERVAL)
                continue

            if not proc_manager.check_still_running():
                log.warning("Process handle lost — detaching.")
                proc_manager.detach()
                reader.invalidate_cache()
                discord_rpc.clear_presence()
                game_was_running = False
                continue

            # ------------------------------------------------------------------
            # Read from WitcherScript memory block
            # ------------------------------------------------------------------
            rp = reader.read_rp_block()

            if rp is not None:
                area_id   = rp["area"]
                diff_int  = rp["difficulty"]
                mod_level = rp["level"]
                game_time = rp["game_time"]
            else:
                area_id = diff_int = mod_level = game_time = None

            level      = reader.read_player_level() or mod_level
            difficulty = DIFFICULTY_MAP.get(diff_int) if diff_int else None
            region     = area_mapper.get_region(area_id) if area_id is not None else "The Continent"
            time_str   = f"{game_time[0]:02d}:{game_time[1]:02d}" if game_time else "?"

            log.info(
                "Level=%-4s  Difficulty=%-25s  Region=%-20s  Time=%s",
                level      if level      is not None else "?",
                difficulty if difficulty is not None else "?",
                region,
                time_str,
            )

            # Update tray tooltip
            lvl_str  = f"Lvl {level}" if level else "Lvl ?"
            diff_str = difficulty or "?"
            icon.title = f"Witcher 3  —  {region}  |  {lvl_str}  ·  {diff_str}  ·  {time_str}"

            # ------------------------------------------------------------------
            # Discord RPC
            # ------------------------------------------------------------------
            if not discord_rpc.is_connected:
                log.info("Connecting to Discord…")
                discord_rpc.connect()

            if discord_rpc.is_connected:
                ok = discord_rpc.update_presence(region, level, difficulty, area_id)
                if not ok:
                    discord_rpc.reconnect()

            stop_event.wait(config.UPDATE_INTERVAL)

    except Exception as exc:
        log.error("Polling loop crashed: %s", exc, exc_info=True)
    finally:
        log.info("Shutting down…")
        discord_rpc.clear_presence()
        discord_rpc.disconnect()
        proc_manager.detach()
        log.info("Done.")


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def main() -> None:
    _setup_logging()

    stop_event = threading.Event()

    menu = pystray.Menu(
        pystray.MenuItem("Witcher 3 Rich Presence", None, enabled=False),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("Quit", lambda icon, item: (stop_event.set(), icon.stop())),
    )

    icon = pystray.Icon(
        "W3RP",
        _make_tray_icon(),
        "Witcher 3 Rich Presence — starting…",
        menu,
    )

    # Polling in background — pystray must own the main thread on Windows
    poll_thread = threading.Thread(
        target=_polling_loop,
        args=(stop_event, icon),
        daemon=True,
    )
    poll_thread.start()

    icon.run()  # blocks until Quit is clicked

    stop_event.set()
    poll_thread.join(timeout=5)


if __name__ == "__main__":
    main()
