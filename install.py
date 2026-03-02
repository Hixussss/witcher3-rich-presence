"""
install.py — Witcher 3 Rich Presence Installer
================================================
Run this once (as script or as W3RP_Install.exe) before launching the app.

What it does:
  1. Detects your Witcher 3 installation (Steam or GOG via Windows registry).
  2. Copies the modRichPresence mod into <TW3>/Mods/.
  3. Asks for your Discord Application ID and saves it to config.ini.

Build as standalone exe (no Python required for users):
    pyinstaller --onefile --name "W3RP_Install" --add-data "mod;mod" install.py
"""

import configparser
import shutil
import sys
import winreg
from pathlib import Path


# ---------------------------------------------------------------------------
# Resource path — works both as .py script and as PyInstaller .exe
# ---------------------------------------------------------------------------

def _resource(relative: str) -> Path:
    """
    Return the absolute path to a bundled resource.
    When running as a PyInstaller exe, resources live in sys._MEIPASS.
    When running as a plain script, they live next to this file.
    """
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).parent))
    return base / relative


def _install_dir() -> Path:
    """Directory where config.ini should be written (next to the exe or script)."""
    if hasattr(sys, "_MEIPASS"):
        return Path(sys.executable).parent
    return Path(__file__).parent


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def banner(text: str) -> None:
    print(f"\n{'=' * 56}")
    print(f"  {text}")
    print(f"{'=' * 56}")


def step(text: str) -> None:
    print(f"\n[*] {text}")


def ok(text: str) -> None:
    print(f"    OK  {text}")


def warn(text: str) -> None:
    print(f"    !!  {text}")


# ---------------------------------------------------------------------------
# Step 1 — Detect Witcher 3 installation path
# ---------------------------------------------------------------------------

_REGISTRY_CANDIDATES = [
    # Steam
    (winreg.HKEY_LOCAL_MACHINE,
     r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\Steam App 292030",
     "InstallLocation"),
    (winreg.HKEY_LOCAL_MACHINE,
     r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall\Steam App 292030",
     "InstallLocation"),
    # GOG
    (winreg.HKEY_LOCAL_MACHINE,
     r"SOFTWARE\GOG.com\Games\1207664663",
     "path"),
    (winreg.HKEY_LOCAL_MACHINE,
     r"SOFTWARE\WOW6432Node\GOG.com\Games\1207664663",
     "path"),
]

_COMMON_PATHS = [
    Path(r"C:\Program Files (x86)\Steam\steamapps\common\The Witcher 3"),
    Path(r"C:\Program Files\Steam\steamapps\common\The Witcher 3"),
    Path(r"C:\GOG Games\The Witcher 3 Wild Hunt"),
    Path(r"C:\Program Files\GOG Galaxy\Games\The Witcher 3 Wild Hunt"),
]


def _try_registry() -> Path | None:
    for hive, subkey, value_name in _REGISTRY_CANDIDATES:
        try:
            with winreg.OpenKey(hive, subkey) as key:
                val, _ = winreg.QueryValueEx(key, value_name)
                p = Path(val)
                if p.exists():
                    return p
        except (FileNotFoundError, OSError):
            continue
    return None


def find_witcher3_path() -> Path:
    step("Detecting Witcher 3 installation…")

    p = _try_registry()
    if p:
        ok(f"Found via registry: {p}")
        return p

    for p in _COMMON_PATHS:
        if p.exists():
            ok(f"Found at default location: {p}")
            return p

    warn("Could not detect Witcher 3 automatically.")
    while True:
        raw = input("    Enter your Witcher 3 installation folder: ").strip().strip('"')
        p = Path(raw)
        if p.exists() and (p / "bin").exists():
            ok(f"Using: {p}")
            return p
        print(f"    Path not valid or Witcher 3 not found there: {p}")


# ---------------------------------------------------------------------------
# Step 2 — Install the mod
# ---------------------------------------------------------------------------

def install_mod(tw3_path: Path) -> None:
    step("Installing modRichPresence…")

    src  = _resource("mod/modRichPresence")
    dest = tw3_path / "Mods" / "modRichPresence"

    if not src.exists():
        warn(f"Mod source not found at: {src}")
        return

    if dest.exists():
        shutil.rmtree(dest)

    shutil.copytree(src, dest)
    ok(f"Mod copied to: {dest}")
    ok("The mod will compile automatically the next time you launch the game.")


# ---------------------------------------------------------------------------
# Step 3 — Discord Client ID → config.ini
# ---------------------------------------------------------------------------

def configure_discord() -> None:
    step("Discord application setup…")

    cfg_path = _install_dir() / "config.ini"

    # Check if already configured
    if cfg_path.exists():
        parser = configparser.ConfigParser()
        parser.read(cfg_path, encoding="utf-8")
        existing = parser.get("W3RP", "discord_client_id", fallback="")
        if existing and existing != "YOUR_DISCORD_APPLICATION_CLIENT_ID":
            ok(f"Discord Client ID already set ({existing[:6]}…) — skipping.")
            reconfigure = input("    Reconfigure? [y/N] ").strip().lower()
            if reconfigure != "y":
                return

    print("""
    To get your Discord Application ID:
      1. Go to https://discord.com/developers/applications
      2. Create a new application (name it "The Witcher 3").
      3. Copy the "Application ID" on the General Information page.
    """)

    while True:
        client_id = input("    Paste your Discord Application ID: ").strip()
        if client_id.isdigit() and len(client_id) >= 17:
            break
        print("    That doesn't look right — Discord IDs are 17-19 digit numbers.")

    parser = configparser.ConfigParser()
    parser["W3RP"] = {"discord_client_id": client_id}
    with open(cfg_path, "w", encoding="utf-8") as f:
        parser.write(f)

    ok(f"Saved to: {cfg_path}")


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def main() -> None:
    banner("Witcher 3 Rich Presence — Installer")

    tw3_path = find_witcher3_path()
    install_mod(tw3_path)
    configure_discord()

    banner("Installation complete!")
    print("""
  Next steps:
    1. Launch The Witcher 3 — the mod compiles on startup (no flags needed).
    2. Load a save.
    3. Launch W3RichPresence.exe — an icon appears in your taskbar.
    """)
    input("  Press Enter to close…")


if __name__ == "__main__":
    main()
