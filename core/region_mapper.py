"""
core/region_mapper.py — AreaNameMapper
========================================
Maps TW3's EAreaName enum (int32) to human-readable region labels.

WHY EAreaName INSTEAD OF WORLD NAME OR COORDINATES
=====================================================
EAreaName is a clean int32 enum that the game maintains per-zone.
It correctly differentiates Velen (9) from Novigrad (1), which the
old world name approach could not (both used the internal name "bob").
No floating-point coordinates, no string pointer chains needed.

EAreaName ENUM VALUES (from witcher-games.fandom.com/wiki/Witcher_3_Enums)
============================================================================
  AN_Undefined            =  0
  AN_NMLandNovigrad       =  1   (No Man's Land + Novigrad — same map)
  AN_Skellige_ArdSkellig  =  2
  AN_Kaer_Morhen          =  3
  AN_Prologue_Village     =  4   (White Orchard)
  AN_Wyzima               =  5   (Vizima — intro/epilogue palace)
  AN_Island_of_Myst       =  6   (Isle of Mysts)
  AN_Spiral               =  7   (The Spiral — in-game purgatory)
  AN_Prologue_Village_Winter = 8 (White Orchard winter — cutscene only)
  AN_Velen                =  9
  AN_CombatTestLevel      = 10   (dev area, should never appear live)
  AN_Dlc_Bob              = 11   (Toussaint — Blood and Wine)

HOW TO FIND THE EAreaName ADDRESS IN CE
=========================================
1. Fast-travel to White Orchard (value = 4) or Velen (value = 9).
2. CE → Value type: 4 Bytes → Exact Value → scan for 4 (or 9).
3. Fast-travel to another region, scan for the new enum value.
4. Repeat once → you'll have 1–3 candidates.
5. Run: python tools/find_pointer_chain.py <address>
6. Fill in the confirmed chain in patterns.py under "current_area".
"""

import logging

log = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# EAreaName → display label
# ---------------------------------------------------------------------------
AREA_NAME_MAP: dict[int, str] = {
    0:  "Loading…",           # AN_Undefined — transitional state
    1:  "No Man's Land",      # AN_NMLandNovigrad (Novigrad side)
    2:  "Skellige",           # AN_Skellige_ArdSkellig
    3:  "Kaer Morhen",        # AN_Kaer_Morhen
    4:  "White Orchard",      # AN_Prologue_Village
    5:  "Vizima",             # AN_Wyzima (imperial palace)
    6:  "Isle of Mysts",      # AN_Island_of_Myst
    7:  "The Spiral",         # AN_Spiral
    9:  "Velen",              # AN_Velen
    11: "Toussaint",          # AN_Dlc_Bob (Blood and Wine)
}

# Kept for reference — the old world-name approach is superseded by EAreaName.
WORLD_NAME_MAP: dict[str, str] = {
    "prolog_village":              "White Orchard",
    "prolog_village_underground":  "White Orchard (Catacombs)",
    "bob":                         "Velen / No Man's Land",
    "novigrad":                    "Novigrad & Velen",
    "skellige":                    "Skellige",
    "kaer_morhen":                 "Kaer Morhen",
    "aftergame":                   "Epilogue",
    "dlc_island":                  "Toussaint",
    "dlc_desert_island":           "The Unseen Elder's Lair",
    "prolog":                      "Prologue",
    "melitele":                    "Temple of Melitele",
}

DEFAULT_REGION = "Unknown Region"


class AreaNameMapper:
    """
    Converts an EAreaName int32 value into a display label.

    Usage:
        mapper = AreaNameMapper()
        label  = mapper.get_region(9)   # → "Velen"
        label  = mapper.get_region(1)   # → "No Man's Land"
    """

    def __init__(
        self,
        area_map: dict[int, str] | None = None,
        default: str = DEFAULT_REGION,
    ) -> None:
        self._map     = area_map if area_map is not None else AREA_NAME_MAP
        self._default = default
        log.info("AreaNameMapper ready: %d area(s) registered.", len(self._map))

    def get_region(self, area_value: int) -> str:
        """
        Return the display label for an EAreaName integer.
        Falls back to DEFAULT_REGION for unknown values (mods, future DLC…).
        """
        label = self._map.get(area_value)
        if label is None:
            log.debug("Unknown EAreaName value %d — no label.", area_value)
            return self._default
        log.debug("EAreaName %d → %r", area_value, label)
        return label


# Backwards-compat alias — kept so existing imports don't break.
WorldNameMapper = AreaNameMapper
