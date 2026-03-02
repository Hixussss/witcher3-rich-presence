# Witcher 3 — Discord Rich Presence

Automatically shows your current region, level, difficulty and in-game time on Discord — in real time, with no game launch flags required.

![Discord Rich Presence preview](https://i.imgur.com/placeholder.png)

---

## How it works

A lightweight WitcherScript mod writes game data (area, difficulty, level, time) into a small memory block every 5 seconds. A Python script reads that block and pushes updates to Discord via Rich Presence.

- **No save file parsing** — all data is read live from memory.
- **No launch flags** — works with a vanilla game launch (Steam/GOG).
- **No achievements disabled** — PC mods do not affect Steam achievements.

---

## Requirements

- **The Witcher 3: Wild Hunt** — Next-Gen (4.x) on Steam or GOG
- **Python 3.11+** — [python.org](https://www.python.org/downloads/)
- **Discord** — running on the same machine

---

## Installation

### 1. Clone or download this repository

```
git clone https://github.com/YOUR_USERNAME/thewitcher3richpresence.git
cd thewitcher3richpresence
```

### 2. Run the installer

```
python install.py
```

The installer will automatically:
- Install Python dependencies (`pymem`, `pypresence`, `psutil`)
- Detect your Witcher 3 folder (Steam or GOG)
- Copy the mod into `<TW3>/Mods/modRichPresence/`
- Ask for your Discord Application ID and save it to `config.py`

### 3. Create a Discord Application

1. Go to [discord.com/developers/applications](https://discord.com/developers/applications)
2. Click **New Application** — name it "The Witcher 3"
3. Copy the **Application ID** from the General Information page
4. In **Rich Presence → Art Assets**, upload images with these exact keys:

| Key | Region |
|---|---|
| `witcher3_logo` | Default / loading screen |
| `white_orchard` | White Orchard |
| `velen` | Velen / No Man's Land / Novigrad |
| `skellige` | Skellige |
| `kaer_morhen` | Kaer Morhen |
| `wyzima` | Wyzima |
| `isle_of_mysts` | Isle of Mysts |
| `the_spiral` | The Spiral |
| `toussaint` | Toussaint (Blood and Wine) |
| `geralt_icon` | Small corner icon (Geralt portrait) |

> Images can be any PNG/JPG, 512×512px minimum. Discord displays the `large_image` as the main artwork, `geralt_icon` as the small corner badge.

---

## Usage

1. Launch **The Witcher 3** and load a save (the mod compiles automatically on first launch)
2. Open a terminal in the project folder and run:

```
python main.py
```

3. Your Discord status updates every 5 seconds with:
   - **Region** — current in-game area
   - **Level** — player level
   - **Difficulty** — Just the Story / Story and Sword / Blood and Broken Bones / Death March
   - **Elapsed time** — how long you've been playing this session

Press `Ctrl+C` to stop.

---

## Configuration

Edit `config.py` to change:

| Setting | Default | Description |
|---|---|---|
| `DISCORD_CLIENT_ID` | *(set by installer)* | Your Discord Application ID |
| `UPDATE_INTERVAL` | `5` | Seconds between presence updates |
| `LOG_LEVEL` | `"INFO"` | `DEBUG` / `INFO` / `WARNING` |

---

## Project structure

```
thewitcher3richpresence/
├── main.py                  # Entry point — polling loop
├── config.py                # User configuration
├── install.py               # One-click installer
├── requirements.txt         # Python dependencies
├── mod/
│   └── modRichPresence/
│       └── content/scripts/local/
│           └── richpresence.ws   # WitcherScript mod
├── core/
│   ├── memory.py            # Memory scanner + RP block reader
│   ├── process.py           # Process attach/detach
│   ├── patterns.py          # AOB pattern definitions
│   └── region_mapper.py     # EAreaName → display label
└── discord/
    └── rpc_client.py        # Discord RPC manager
```

---

## Troubleshooting

**Region shows "Loading…" for a few seconds after loading a save**
Normal — the mod updates the area every 5 seconds. It will correct itself quickly.

**Discord presence not showing**
- Make sure Discord is running before `main.py`
- Check that your `DISCORD_CLIENT_ID` in `config.py` is correct
- Discord must have "Activity Status" enabled in User Settings → Activity Privacy

**Mod not compiling / script error on game launch**
- Verify the mod is in `<TW3>/Mods/modRichPresence/content/scripts/local/richpresence.ws`
- Make sure no other mod conflicts with `CR4Player.OnSpawned`

---

## License

MIT — do whatever you want with it.
