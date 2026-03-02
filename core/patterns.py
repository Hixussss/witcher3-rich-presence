"""
core/patterns.py — AOB Pattern Catalog
========================================

HOW PATTERN (AOB) SCANNING WORKS
==================================
Modern 64-bit games use position-independent code. All data access goes
through RIP-relative addressing:

    48 8B 05 XX XX XX XX       MOV RAX, [RIP + disp32]

The four XX bytes are a *signed* 32-bit offset from the instruction that
immediately follows (i.e., from address = match_addr + 7 in this case).

Resolution formula:
    data_ptr = (match_addr + rel_offset + 4) + int32_le(XX XX XX XX)

Where:
    rel_offset  — byte index inside the matched pattern where disp32 starts
    +4          — skips over the 4-byte disp32 field itself

After resolving data_ptr, we usually dereference it (the pointer points
to a struct in heap/static memory), then add a field_offset.

Final address = *data_ptr + field_offset

HOW TO FIND REAL SIGNATURES WITH CHEAT ENGINE
===============================================
  1. Launch Cheat Engine → File → Open Process → witcher3.exe
  2. Scan for the value (e.g., player level) using "Value type: 4 Bytes".
  3. Right-click a confirmed result → "Find out what accesses this address".
  4. Perform an in-game action that changes the value.
  5. Cheat Engine lists every instruction that read/wrote the address.
  6. Click an entry → "Show disassembly".
  7. Copy ~8–16 bytes around the instruction:
       - Replace the 4-byte disp32 field with ?? ?? ?? ??
       - Replace any other bytes that vary by game version with ??
       - Keep enough fixed bytes on both sides to make the pattern unique.
  8. Back in Cheat Engine: Ctrl+F → "Array of byte" → paste pattern.
     Confirm exactly ONE match.
  9. Note: rel_offset = index of the first ?? group, field_offset = struct
     offset seen in the disassembly ([rbx + 0x10] → field_offset = 0x10).

PATTERN FORMAT
==============
Space-separated hex bytes. '??' is a wildcard (matches any byte).
Example: "48 8B 05 ?? ?? ?? ?? 48 85 C0 74 0E"
"""

from dataclasses import dataclass, field
from typing import Optional


@dataclass(frozen=True)
class PatternDefinition:
    """
    Describes how to resolve a game data address, either via AOB scan or a
    known static module offset.

    Attributes
    ----------
    name                 : Human-readable label used in log messages.
    pattern              : Space-separated hex bytes; '??' = wildcard.
                           Ignored when static_module_offset is set.
    rel_offset           : Byte index within the matched pattern where the
                           4-byte RIP-relative disp32 begins.
                           Ignored when static_module_offset is set.
    extra_deref          : If True, dereference the resolved slot address once
                           to obtain the first runtime pointer.
                           Set False only for true static globals (rare).
    pointer_offsets      : Additional pointer hops after the first dereference.
                           Each int is added to the current pointer, then the
                           result is dereferenced.
                           Example: (0xBE28, 0x60) means:
                             ptr = deref(slot)            # extra_deref step
                             ptr = deref(ptr + 0xBE28)    # hop 1
                             ptr = deref(ptr + 0x60)      # hop 2
                             data = ptr + field_offset
    field_offset         : Final byte offset from the last resolved pointer to
                           the target data field. Not dereferenced.
    module               : Name of the PE module to scan.
    static_module_offset : When set, skip the AOB scan entirely and compute the
                           static slot as: module_base + static_module_offset.
                           Use when the slot offset is already confirmed by a
                           pointer scan tool and no pattern exists yet.
    """

    name: str
    pattern: str
    rel_offset: int
    extra_deref: bool
    pointer_offsets: tuple[int, ...] = ()
    field_offset: int = 0
    module: str = "witcher3.exe"
    static_module_offset: Optional[int] = None


# =============================================================================
# PATTERN CATALOG
# =============================================================================
# All patterns below are PLACEHOLDERS.
# They illustrate the expected shape of real Witcher 3 patterns but MUST be
# replaced with byte sequences found via Cheat Engine or a disassembler
# (IDA Pro / Ghidra / x64dbg) on your specific game version / patch.
#
# Each comment block explains:
#   • What code to look for in the disassembly.
#   • Which bytes are stable vs. which should be wildcarded.
# =============================================================================

PATTERNS: dict[str, PatternDefinition] = {}

# -----------------------------------------------------------------------------
# PLAYER LEVEL
# -----------------------------------------------------------------------------
# Confirmed via Cheat Engine session.
# See inline comments inside PatternDefinition below for the full derivation.
#
PATTERNS["player_level"] = PatternDefinition(
    name="Player Level",
    # PATTERN INCOMPLETE — field_offset and pointer chain are confirmed;
    # the pattern string itself must be filled in once you scroll up in the
    # CE disassembler and find the MOV RAX,[RIP+disp32] root instruction.
    #
    # Confirmed pointer chain (from CE dump at witcher3.exe+1ED3B08):
    #   deref(rip_resolved)          → ptr_root
    #   deref(ptr_root  + 0xBE28)   → ptr_mid
    #   deref(ptr_mid   + 0x60)     → struct_base  (= 0x1C17AC5C190)
    #   struct_base + 0x308         → int32 player_level
    #
    # field_offset = 0x308 confirmed: [rcx+00000308] at witcher3.exe+1ED3B1C,
    #   RCX=0x1C17AC5C190, level_addr=0x1C17AC5C498, 0x190+0x308=0x498 ✓
    # Pattern confirmed from CE — witcher3.exe+1ED3AF8 to +1ED3B07:
    #
    #   +1ED3AF8  48 8B 05 ?? ?? ?? ??        mov rax,[rip+disp32]   → [witcher3.exe+57F78B8]
    #   +1ED3AFF  83 B8 30 BE 00 00 0C        cmp dword ptr [rax+BE30h],0C
    #   +1ED3B06  7E ??                       jle ...
    #
    # Fixed bytes: 48 8B 05 | 83 B8 30 BE 00 00 0C | 7E
    # Wildcarded : disp32 (4 bytes at index 3) + jle target (1 byte at index 14)
    pattern="48 8B 05 ?? ?? ?? ?? 83 B8 30 BE 00 00 0C 7E ??",
    rel_offset=3,        # disp32 starts at byte index 3 inside the pattern
    extra_deref=True,
    pointer_offsets=(0xBE28, 0x60),   # confirmed: +1ED3B08 [rax+BE28], +1ED3B0F [rax+60]
    field_offset=0x308,               # confirmed: [rcx+308h] at +1ED3B1C
    module="witcher3.exe",
)

# -----------------------------------------------------------------------------
# IN-GAME TIME
# -----------------------------------------------------------------------------
# TW3 tracks an internal day/night clock.  The raw value is likely one of:
#   - A uint32/int32 representing total in-game seconds
#   - A float/double representing hours (0.0–24.0)
#
# HOW TO FIND IT
# ==============
# 1. In the TW3 debug console, run:  gettime  (or setTime / time)
#    Note the displayed hour value (e.g. "14.5" = 14:30).
# 2. In CE, scan for that value:
#      – Try "Float" first, then "Double", then "4 Bytes" (int seconds)
# 3. Use setTime(x) to advance an hour; Next Scan for new value.
# 4. Narrow to 1 address → run find_pointer_chain.py on it.
# 5. Fill in static_module_offset (or pattern) and field_offset below.
#
PATTERNS["game_time"] = PatternDefinition(
    name="Game Time",
    # PLACEHOLDER — fill in after console + CE exploration.
    pattern="?? ?? ?? ?? ?? ?? ?? ?? ?? ?? ?? ?? ?? ?? ?? ??",  # unused
    rel_offset=3,
    extra_deref=True,
    pointer_offsets=(),    # fill in from find_pointer_chain result
    field_offset=0x00,     # fill in: offset to the time value inside the struct
    module="witcher3.exe",
    static_module_offset=None,   # fill in: confirmed module slot offset
)

# -----------------------------------------------------------------------------
# CURRENT AREA (EAreaName enum — int32)
# -----------------------------------------------------------------------------
# Replaces the old world_name string approach.
# EAreaName is a clean int32 that correctly differentiates all regions,
# including Velen (9) vs Novigrad (1) which "bob" world name could not.
#
# EAreaName values:
#   0=Loading  1=No Man's Land  2=Skellige  3=Kaer Morhen  4=White Orchard
#   5=Vizima   6=Isle of Mysts  7=The Spiral  9=Velen  11=Toussaint
#
# HOW TO FIND IT IN CHEAT ENGINE
# =================================
# 1. Fast-travel to White Orchard (EAreaName=4) or Velen (EAreaName=9).
# 2. CE → Value type: 4 Bytes → Exact Value → scan for 4 (or 9).
# 3. Fast-travel to another zone → Next Scan for the new value.
# 4. Repeat once → should be 1-3 candidates.
# 5. python tools/find_pointer_chain.py <address>
# 6. Fill in static_module_offset + pointer_offsets + field_offset below.
#
PATTERNS["current_area"] = PatternDefinition(
    name="Current Area (EAreaName)",
    # PLACEHOLDER — fill in after CE scan + find_pointer_chain.py
    pattern="?? ?? ?? ?? ?? ?? ?? ?? ?? ?? ?? ?? ?? ?? ?? ??",  # unused
    rel_offset=3,
    extra_deref=True,
    pointer_offsets=(),    # fill in from find_pointer_chain result
    field_offset=0x00,     # fill in: offset to EAreaName int32 in the struct
    module="witcher3.exe",
    static_module_offset=None,   # fill in once confirmed
)

# -----------------------------------------------------------------------------
# GAME DIFFICULTY
# -----------------------------------------------------------------------------
# What to look for:
#   The difficulty setting is stored as an int32 enum inside a game-options
#   or game-session struct, usually read at startup or when the UI queries it.
#
#   In disassembly:
#       48 8B 05 XX XX XX XX   MOV RAX, [RIP+disp32]   ; CGameSessionManager*
#       48 85 C0               TEST RAX, RAX
#       74 XX                  JZ   <null>
#       8B 48 04               MOV ECX, [RAX + 0x04]   ; .difficulty at +0x04
#
#   Pattern:
#       "48 8B 05 ?? ?? ?? ?? 48 85 C0 74 ?? 8B 48 04"
#
#   rel_offset   = 3
#   field_offset = 0x04
#
PATTERNS["game_difficulty"] = PatternDefinition(
    name="Game Difficulty",
    # Confirmed via find_pointer_chain.py on address 0x1FBE779E5D4.
    # Pointer scan result (render.txt):
    #   witcher3.exe+59FF650  →  [+0xC88 deref]  →  [+0x4C4]  →  int32 difficulty
    #
    # Resolution:
    #   slot      = module_base + 0x59FF650          (static slot confirmed)
    #   ptr_root  = deref(slot)
    #   ptr_mid   = deref(ptr_root + 0xC88)
    #   difficulty_addr = ptr_mid + 0x4C4            (int32 EDifficultyMode)
    #
    # EDifficultyMode: 1=Just the Story, 2=Story and Sword,
    #                  3=Blood and Broken Bones, 4=Death March
    #
    # AOB pattern is not yet found — using static_module_offset instead.
    pattern="?? ?? ?? ?? ?? ?? ?? ?? ?? ?? ?? ?? ?? ?? ?? ??",  # unused
    rel_offset=3,                                                # unused
    extra_deref=True,
    pointer_offsets=(0xC88,),
    field_offset=0x4C4,
    module="witcher3.exe",
    static_module_offset=0x59FF650,
)

# -----------------------------------------------------------------------------
# PLAYER WORLD POSITION — shared base pattern
# -----------------------------------------------------------------------------
# What to look for:
#   World position is part of a CEntity / CWorldTransform struct.
#   The renderer or physics engine reads it every frame via SSE instructions:
#
#       48 8B 05 XX XX XX XX   MOV RAX, [RIP+disp32]   ; CPlayer* or CEntity*
#       F3 0F 10 80 40 00 00 00 MOVSS XMM0, [RAX+0x40]  ; X
#       F3 0F 10 88 44 00 00 00 MOVSS XMM1, [RAX+0x44]  ; Y
#       F3 0F 10 90 48 00 00 00 MOVSS XMM2, [RAX+0x48]  ; Z
#
#   Scan for the MOV RAX,[RIP+disp32] that precedes the MOVSS sequence:
#       "48 8B 05 ?? ?? ?? ?? F3 0F 10 80 40 00 00 00"
#
#   rel_offset   = 3
#   field_offset = 0x40 for X, 0x44 for Y, 0x48 for Z
#
_POS_BASE = PatternDefinition(
    name="Player Position (base)",
    # PLACEHOLDER — replace with real bytes from your game version.
    pattern="48 8B 05 ?? ?? ?? ?? F3 0F 10 80 40 00 00 00",
    rel_offset=3,
    extra_deref=True,
    field_offset=0x40,   # overridden per-axis below
    module="witcher3.exe",
)

PATTERNS["player_pos_x"] = PatternDefinition(
    name="Player Position X",
    pattern=_POS_BASE.pattern,
    rel_offset=_POS_BASE.rel_offset,
    extra_deref=_POS_BASE.extra_deref,
    field_offset=0x40,   # float X
    module=_POS_BASE.module,
)
PATTERNS["player_pos_y"] = PatternDefinition(
    name="Player Position Y",
    pattern=_POS_BASE.pattern,
    rel_offset=_POS_BASE.rel_offset,
    extra_deref=_POS_BASE.extra_deref,
    field_offset=0x44,   # float Y (next float in struct)
    module=_POS_BASE.module,
)
PATTERNS["player_pos_z"] = PatternDefinition(
    name="Player Position Z",
    pattern=_POS_BASE.pattern,
    rel_offset=_POS_BASE.rel_offset,
    extra_deref=_POS_BASE.extra_deref,
    field_offset=0x48,   # float Z
    module=_POS_BASE.module,
)
