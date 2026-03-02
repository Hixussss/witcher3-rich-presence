"""
core/memory.py — MemoryScanner & WitcherDataReader
====================================================

MemoryScanner
    Low-level engine that:
      1. Scans a PE module's memory for a byte pattern (with ?? wildcards).
      2. Resolves a RIP-relative disp32 field inside the match to an address.
      3. Optionally dereferences a pointer and adds a field offset.
      4. Reads typed values (int32, float, uint64) with full exception safety.

WitcherDataReader
    High-level façade that uses MemoryScanner + PATTERNS to expose:
      - read_player_level()   → int | None
      - read_difficulty()     → str | None
      - read_coordinates()    → tuple[float, float, float] | None
    It caches resolved addresses so pattern scanning happens once per session.
"""

import ctypes
import ctypes.wintypes
import logging
import struct
from typing import Optional

import pymem
import pymem.process

from core.patterns import PatternDefinition, PATTERNS
from core.process import ProcessManager

log = logging.getLogger(__name__)


# =============================================================================
# MemoryScanner
# =============================================================================

class MemoryScanner:
    """
    Pure-read AOB scanner and pointer resolver.

    All memory access goes through pymem's read_bytes / read_* wrappers,
    which call ReadProcessMemory internally. WriteProcessMemory is never used.
    """

    # Scan module memory in 1 MB chunks to keep peak allocation low.
    _CHUNK_SIZE = 0x100_000

    # Windows MEMORY_BASIC_INFORMATION for 64-bit processes.
    class _MBI(ctypes.Structure):
        _fields_ = [
            ("BaseAddress",       ctypes.c_ulonglong),
            ("AllocationBase",    ctypes.c_ulonglong),
            ("AllocationProtect", ctypes.c_ulong),
            ("PartitionId",       ctypes.c_ushort),
            ("_pad",              ctypes.c_ushort),
            ("RegionSize",        ctypes.c_ulonglong),
            ("State",             ctypes.c_ulong),
            ("Protect",           ctypes.c_ulong),
            ("Type",              ctypes.c_ulong),
            ("_pad2",             ctypes.c_ulong),
        ]

    _MEM_COMMIT    = 0x1000
    # Readable page protection flags (no guard, no no-access)
    _READABLE_PROT = {0x02, 0x04, 0x20, 0x40}  # R, RW, ER, ERW

    def __init__(self, process_manager: ProcessManager) -> None:
        self._proc = process_manager

    @property
    def _pm(self) -> Optional[pymem.Pymem]:
        return self._proc.pm

    # ------------------------------------------------------------------
    # Pattern compilation
    # ------------------------------------------------------------------

    @staticmethod
    def _compile_pattern(pattern_str: str) -> tuple[bytes, bytes]:
        """
        Turn a human-readable pattern string into (needle, mask) byte pairs.

        '??' → needle byte = 0x00, mask byte = 0x00 (wildcard; ignored)
        'XX' → needle byte = 0xXX, mask byte = 0xFF (must match exactly)

        Comparison:  (data[i] & mask[i]) == (needle[i] & mask[i])
        """
        parts = pattern_str.upper().split()
        needle = bytearray(len(parts))
        mask   = bytearray(len(parts))
        for i, p in enumerate(parts):
            if p == "??":
                needle[i] = 0x00
                mask[i]   = 0x00
            else:
                needle[i] = int(p, 16)
                mask[i]   = 0xFF
        return bytes(needle), bytes(mask)

    @staticmethod
    def _match_at(data: bytes, offset: int, needle: bytes, mask: bytes) -> bool:
        """Return True if data[offset:] matches needle under mask."""
        end = offset + len(needle)
        if end > len(data):
            return False
        for i in range(len(needle)):
            if mask[i] and data[offset + i] != needle[i]:
                return False
        return True

    # ------------------------------------------------------------------
    # Module scanning
    # ------------------------------------------------------------------

    def scan_module(self, module_name: str, pattern_str: str) -> Optional[int]:
        """
        Scan the entire image of *module_name* for *pattern_str*.

        Returns the absolute virtual address of the first match, or None.

        The scan reads the module in overlapping chunks so that a pattern
        straddling a chunk boundary is not missed.
        """
        if self._pm is None:
            return None

        try:
            mod = pymem.process.module_from_name(
                self._pm.process_handle, module_name
            )
        except Exception as exc:
            log.error("Cannot locate module '%s': %s", module_name, exc)
            return None

        base: int = mod.lpBaseOfDll
        size: int = mod.SizeOfImage
        log.debug("Scanning %s: base=0x%X  size=0x%X", module_name, base, size)

        needle, mask = self._compile_pattern(pattern_str)
        plen = len(needle)

        offset = 0
        while offset < size:
            read_size = min(self._CHUNK_SIZE, size - offset)
            try:
                chunk: bytes = self._pm.read_bytes(base + offset, read_size)
            except Exception:
                # Unreadable page (e.g., guard page) — skip ahead.
                offset += self._CHUNK_SIZE
                continue

            for i in range(len(chunk) - plen + 1):
                if self._match_at(chunk, i, needle, mask):
                    found = base + offset + i
                    log.debug("Pattern matched at 0x%X", found)
                    return found

            # Overlap by (plen - 1) so a match on the boundary is not skipped.
            offset += self._CHUNK_SIZE - (plen - 1)

        log.warning(
            "Pattern not found in %s: %s…",
            module_name,
            pattern_str[:48],
        )
        return None

    # ------------------------------------------------------------------
    # RIP-relative resolution
    # ------------------------------------------------------------------

    def resolve_rip_relative(
        self, match_addr: int, rel_offset: int
    ) -> Optional[int]:
        """
        Extract the 4-byte signed disp32 at (match_addr + rel_offset) and
        compute the absolute target address:

            target = (match_addr + rel_offset + 4) + disp32

        The "+ 4" accounts for the 4 bytes of disp32 itself, making the
        base the address of the instruction that follows the field.
        """
        if self._pm is None:
            return None
        try:
            raw = self._pm.read_bytes(match_addr + rel_offset, 4)
            disp32: int = struct.unpack("<i", raw)[0]   # signed LE int32
            next_instr  = match_addr + rel_offset + 4
            target      = next_instr + disp32
            log.debug(
                "RIP-rel: 0x%X + %d(rel) + 4 + %d(disp) = 0x%X",
                match_addr, rel_offset, disp32, target,
            )
            return target
        except Exception as exc:
            log.debug("resolve_rip_relative failed at 0x%X: %s", match_addr, exc)
            return None

    # ------------------------------------------------------------------
    # Typed, safe reads
    # ------------------------------------------------------------------

    def safe_read_ptr(self, address: int) -> Optional[int]:
        """Read a 64-bit pointer. Returns None on failure or null pointer."""
        if not self._pm or address == 0:
            return None
        try:
            val: int = self._pm.read_ulonglong(address)
            return val if val else None
        except Exception as exc:
            log.debug("safe_read_ptr(0x%X): %s", address, exc)
            return None

    def safe_read_int32(self, address: int) -> Optional[int]:
        """Read a signed 32-bit integer. Returns None on failure."""
        if not self._pm or address == 0:
            return None
        try:
            return self._pm.read_int(address)
        except Exception as exc:
            log.debug("safe_read_int32(0x%X): %s", address, exc)
            return None

    def safe_read_float(self, address: int) -> Optional[float]:
        """Read a 32-bit IEEE 754 float. Returns None on failure."""
        if not self._pm or address == 0:
            return None
        try:
            return self._pm.read_float(address)
        except Exception as exc:
            log.debug("safe_read_float(0x%X): %s", address, exc)
            return None

    def safe_read_double(self, address: int) -> Optional[float]:
        """Read a 64-bit IEEE 754 double. Returns None on failure."""
        if not self._pm or address == 0:
            return None
        try:
            raw = self._pm.read_bytes(address, 8)
            return struct.unpack("<d", raw)[0]
        except Exception as exc:
            log.debug("safe_read_double(0x%X): %s", address, exc)
            return None

    def safe_read_string(self, address: int, max_length: int = 64) -> Optional[str]:
        """
        Read a null-terminated ASCII/UTF-8 string from address.

        TW3 world names are short ASCII identifiers ("bob", "novigrad"…).
        We read up to max_length bytes and stop at the first null byte.
        Returns None if the address is invalid or the result is not printable.
        """
        if not self._pm or address == 0:
            return None
        try:
            raw = self._pm.read_bytes(address, max_length)
        except Exception as exc:
            log.debug("safe_read_string(0x%X): %s", address, exc)
            return None

        # Slice at first null byte
        null_pos = raw.find(b"\x00")
        if null_pos == 0:
            return None          # empty string — pointer is probably stale
        chunk = raw[:null_pos] if null_pos != -1 else raw

        try:
            text = chunk.decode("ascii")
        except UnicodeDecodeError:
            log.debug("safe_read_string(0x%X): non-ASCII content", address)
            return None

        # Sanity check: world names are lowercase alphanumeric + underscore
        if not all(c.isalnum() or c == "_" for c in text):
            log.debug("safe_read_string(0x%X): suspicious content %r", address, text)
            return None

        return text

    # ------------------------------------------------------------------
    # Full process memory scan (for WitcherScript magic block)
    # ------------------------------------------------------------------

    def scan_process_memory(self, pattern: bytes) -> Optional[int]:
        """
        Scan ALL committed, readable memory regions of the game process
        for the given byte pattern.

        Used to locate the CRichPresenceBlock written by modRichPresence.
        The scan is slow (~1-3 s) but runs only once; the result is cached
        by WitcherDataReader.

        Returns the virtual address of the first match, or None.
        """
        if self._pm is None:
            return None

        kernel32 = ctypes.windll.kernel32
        mbi      = self._MBI()
        addr     = 0
        plen     = len(pattern)

        while addr < 0x7FFFFFFFFFFF:
            queried = kernel32.VirtualQueryEx(
                self._pm.process_handle,
                ctypes.c_ulonglong(addr),
                ctypes.byref(mbi),
                ctypes.sizeof(mbi),
            )
            if not queried:
                break

            region_end = mbi.BaseAddress + mbi.RegionSize

            if (mbi.State == self._MEM_COMMIT
                    and mbi.Protect in self._READABLE_PROT
                    and mbi.RegionSize <= 0x4000_0000):   # skip huge mapped files
                try:
                    chunk = self._pm.read_bytes(mbi.BaseAddress, mbi.RegionSize)
                    idx   = chunk.find(pattern)
                    if idx != -1:
                        found = mbi.BaseAddress + idx
                        log.debug("Magic found at 0x%X", found)
                        return found
                except Exception:
                    pass

            addr = region_end

        return None

    # ------------------------------------------------------------------
    # Full pattern resolution pipeline
    # ------------------------------------------------------------------

    def resolve_pattern(self, definition: PatternDefinition) -> Optional[int]:
        """
        End-to-end resolution for one PatternDefinition.

          Step 1 — locate the static pointer slot, either by:
                   (a) AOB scan + RIP-relative resolution, or
                   (b) module_base + static_module_offset (when already known).
          Step 2 — if extra_deref: dereference that slot to get ptr_root.
          Step 3 — for each offset in pointer_offsets:
                     ptr = deref(ptr + offset)
          Step 4 — final address = ptr + field_offset  (not dereferenced).

        Returns the final readable data address, or None if any step fails.
        """
        if self._pm is None:
            return None

        # Step 1 — resolve the static pointer slot address
        if definition.static_module_offset is not None:
            # Fast path: slot offset is already confirmed, skip AOB scan.
            try:
                mod = pymem.process.module_from_name(
                    self._pm.process_handle, definition.module
                )
                ptr_addr = mod.lpBaseOfDll + definition.static_module_offset
                log.debug(
                    "[%s] static offset 0x%X → slot=0x%X",
                    definition.name, definition.static_module_offset, ptr_addr,
                )
            except Exception as exc:
                log.error(
                    "[%s] cannot get base for '%s': %s",
                    definition.name, definition.module, exc,
                )
                return None
        else:
            # AOB scan path
            match_addr = self.scan_module(definition.module, definition.pattern)
            if match_addr is None:
                return None

            ptr_addr = self.resolve_rip_relative(match_addr, definition.rel_offset)
            if ptr_addr is None:
                return None

        # Step 3 — first dereference (pointer slot → runtime object root)
        if not definition.extra_deref:
            # Rare case: the resolved address IS the data (static global).
            return ptr_addr + definition.field_offset

        current_ptr = self.safe_read_ptr(ptr_addr)
        if current_ptr is None:
            log.debug(
                "[%s] null root pointer at 0x%X — game object not initialised?",
                definition.name, ptr_addr,
            )
            return None

        # Step 4 — traverse additional pointer hops
        for hop_offset in definition.pointer_offsets:
            hop_addr = current_ptr + hop_offset
            current_ptr = self.safe_read_ptr(hop_addr)
            if current_ptr is None:
                log.debug(
                    "[%s] null pointer at hop 0x%X+0x%X — chain broken.",
                    definition.name, current_ptr or 0, hop_offset,
                )
                return None

        # Step 5 — final field address
        final = current_ptr + definition.field_offset
        log.debug("[%s] resolved to 0x%X", definition.name, final)
        return final


# =============================================================================
# WitcherDataReader
# =============================================================================

class WitcherDataReader:
    """
    High-level game-data reader.

    Resolved addresses are cached on first use and reused on subsequent ticks.
    Call invalidate_cache() after a game restart so patterns are re-scanned.
    """

    # Source: EDifficultyMode enum extrait des scripts du jeu (witchscript)
    #   EDM_NotSet   = 0  (état transitoire, ignoré)
    #   EDM_Easy     = 1  → Just the Story
    #   EDM_Medium   = 2  → Story and Sword
    #   EDM_Hard     = 3  → Blood and Broken Bones
    #   EDM_Hardcore = 4  → Death March
    DIFFICULTY_MAP: dict[int, str] = {
        1: "Just the Story",
        2: "Story and Sword",
        3: "Blood and Broken Bones",
        4: "Death March",
    }

    # Reasonable bounds for Witcher 3 player level (1..100 base, 1..200 NG+)
    _LEVEL_MIN = 1
    _LEVEL_MAX = 200

    # Loose world-space bound; anything beyond ±1 000 000 is almost certainly
    # a bad read.
    _COORD_ABS_MAX = 1_000_000.0

    def __init__(self, scanner: MemoryScanner) -> None:
        self._scanner = scanner
        self._cache: dict[str, Optional[int]] = {}

    # ------------------------------------------------------------------
    # Cache management
    # ------------------------------------------------------------------

    def invalidate_cache(self) -> None:
        """
        Discard all cached addresses.
        Must be called whenever the game process restarts, because the
        module may load at a different base address (ASLR).
        """
        self._cache.clear()
        log.debug("Address cache cleared.")

    def _get_addr(self, key: str) -> Optional[int]:
        """Return a cached address, or scan for it if not yet resolved."""
        if key not in self._cache:
            defn = PATTERNS.get(key)
            if defn is None:
                log.error("No pattern defined for key '%s'.", key)
                self._cache[key] = None
            else:
                self._cache[key] = self._scanner.resolve_pattern(defn)
                if self._cache[key] is None:
                    log.warning(
                        "Pattern '%s' could not be resolved — "
                        "placeholder signature needs updating.",
                        key,
                    )
        return self._cache[key]

    def _invalidate_key(self, key: str) -> None:
        """Remove one key from the cache so it is re-scanned next tick."""
        self._cache.pop(key, None)

    # ------------------------------------------------------------------
    # Public reads
    # ------------------------------------------------------------------

    def read_player_level(self) -> Optional[int]:
        """
        Read the current player level as a signed int32.
        Returns None if the address could not be resolved or the value
        is outside [1, 200] (sanity check against bad reads).
        """
        addr = self._get_addr("player_level")
        if addr is None:
            return None

        val = self._scanner.safe_read_int32(addr)
        if val is None:
            return None

        if not (self._LEVEL_MIN <= val <= self._LEVEL_MAX):
            log.debug(
                "Player level %d out of expected range — invalidating.", val
            )
            self._invalidate_key("player_level")
            return None

        return val

    def read_difficulty(self) -> Optional[str]:
        """
        Read the game difficulty as a string label.
        Returns None if the address is unresolved or the enum value is unknown.
        """
        addr = self._get_addr("game_difficulty")
        if addr is None:
            return None

        val = self._scanner.safe_read_int32(addr)
        if val is None:
            return None

        label = self.DIFFICULTY_MAP.get(val)
        if label is None:
            log.debug("Unknown difficulty enum value: %d", val)
            # Don't invalidate — the value might legitimately be unexpected
            # during menu transitions.
        return label

    def read_game_time(self) -> Optional[tuple[int, int]]:
        """
        Read the current in-game time.

        Returns (hours, minutes) as a tuple, or None if unresolved.
        The raw value format (seconds int, float hours, etc.) is determined
        by what the console/CE exploration reveals; adjust the conversion below.
        """
        addr = self._get_addr("game_time")
        if addr is None:
            return None

        # --- Try int32 first (seconds since midnight) ---
        raw = self._scanner.safe_read_int32(addr)
        if raw is not None and 0 <= raw < 86400:
            hours   = (raw // 3600) % 24
            minutes = (raw % 3600) // 60
            return (hours, minutes)

        # --- Fallback: try double (fractional hours 0.0–24.0) ---
        raw_d = self._scanner.safe_read_double(addr)
        if raw_d is not None and 0.0 <= raw_d < 24.0:
            hours   = int(raw_d) % 24
            minutes = int((raw_d % 1.0) * 60)
            return (hours, minutes)

        log.debug("game_time: unexpected raw value at 0x%X", addr)
        return None

    def read_coordinates(self) -> Optional[tuple[float, float, float]]:
        """
        Read the player's world position as (X, Y, Z) doubles.
        Returns None if any coordinate address is unresolved.
        """
        ax = self._get_addr("player_pos_x")
        ay = self._get_addr("player_pos_y")
        az = self._get_addr("player_pos_z")
        if ax is None or ay is None or az is None:
            return None

        x = self._scanner.safe_read_double(ax)
        y = self._scanner.safe_read_double(ay)
        z = self._scanner.safe_read_double(az)
        if x is None or y is None or z is None:
            return None

        if not all(abs(v) < self._COORD_ABS_MAX for v in (x, y, z)):
            log.debug("Coordinates out of bounds: (%.1f, %.1f, %.1f)", x, y, z)
            return None

        return (x, y, z)

    # ------------------------------------------------------------------
    # WitcherScript rich presence block reader
    # ------------------------------------------------------------------

    # Magic = 0x57335250 ("W3RP") written by modRichPresence
    _RP_MAGIC        = struct.pack("<I", 0x57335250)
    _RP_BLOCK_FIELDS = 5   # area, difficulty, level, timeH, timeM

    def _find_rp_block(self) -> Optional[int]:
        """
        Scan all process memory for the CRichPresenceBlock magic signature.
        Returns the address of the 'area' field (= magic_addr + 4), or None.
        This runs once and the result is cached in self._cache['rp_block'].
        """
        log.info("Scanning for CRichPresenceBlock magic (first call this session)…")
        magic_addr = self._scanner.scan_process_memory(self._RP_MAGIC)
        if magic_addr is None:
            log.warning(
                "CRichPresenceBlock not found — is modRichPresence installed "
                "and has a save been loaded in-game?"
            )
            return None
        data_addr = magic_addr + 4          # skip the 4-byte magic itself
        log.info("CRichPresenceBlock data at 0x%X", data_addr)
        return data_addr

    def read_rp_block(self) -> Optional[dict]:
        """
        Read all Rich Presence values from the WitcherScript memory block.

        Returns a dict with keys:
            area       (int)         — EAreaName enum
            difficulty (int)         — EDifficultyMode enum
            level      (int)         — player level
            game_time  (int, int)    — (hour, minute)
        or None if the block has not been found yet.
        """
        if "rp_block" not in self._cache:
            self._cache["rp_block"] = self._find_rp_block()

        base = self._cache["rp_block"]
        if base is None:
            return None

        try:
            raw  = self._scanner._pm.read_bytes(base, self._RP_BLOCK_FIELDS * 4)
            area, diff, level, timeH, timeM = struct.unpack("<iiiii", raw)
        except Exception as exc:
            log.debug("read_rp_block failed: %s — invalidating cache.", exc)
            self._cache.pop("rp_block", None)
            return None

        # Sanity-check values; if they're nonsense the block moved (GC edge-case)
        if not (0 <= area <= 15 and 0 <= diff <= 4
                and 1 <= level <= 200
                and 0 <= timeH <= 23 and 0 <= timeM <= 59):
            log.debug(
                "read_rp_block: implausible values (area=%d diff=%d lvl=%d) "
                "— invalidating.", area, diff, level,
            )
            self._cache.pop("rp_block", None)
            return None

        return {
            "area":       area,
            "difficulty": diff,
            "level":      level,
            "game_time":  (timeH, timeM),
        }

    def read_current_area(self) -> Optional[int]:
        """
        Read the current EAreaName enum value (int32).

        EAreaName: 0=Loading, 1=No Man's Land, 2=Skellige, 3=Kaer Morhen,
                   4=White Orchard, 5=Vizima, 9=Velen, 11=Toussaint.
        Returns None if the address is unresolved or value is out of range.
        """
        addr = self._get_addr("current_area")
        if addr is None:
            return None

        val = self._scanner.safe_read_int32(addr)
        if val is None:
            return None

        if val < 0 or val > 50:
            log.debug("EAreaName value %d out of expected range — ignoring.", val)
            return None

        return val
