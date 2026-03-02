"""
core/process.py — ProcessManager
=================================
Handles attaching to witcher3.exe in read-only mode.

Why read-only?
  pymem.Pymem() opens the target process with:
      PROCESS_VM_READ | PROCESS_QUERY_INFORMATION
  These flags grant read access only. WriteProcessMemory is never called.
  No DLL injection, no code caves, no patches — purely observational.
"""

import logging
from typing import Optional

import psutil
import pymem
import pymem.exception
import pymem.process

log = logging.getLogger(__name__)


class ProcessManager:
    """
    Manages the lifetime of the read-only handle to witcher3.exe.

    Usage:
        mgr = ProcessManager("witcher3.exe")
        if mgr.attach():
            pm = mgr.pm   # use pymem handle for reads
        mgr.detach()
    """

    def __init__(self, process_name: str = "witcher3.exe") -> None:
        self.process_name = process_name
        self._pm: Optional[pymem.Pymem] = None

    # ------------------------------------------------------------------
    # Public properties
    # ------------------------------------------------------------------

    @property
    def is_attached(self) -> bool:
        return self._pm is not None

    @property
    def pm(self) -> Optional[pymem.Pymem]:
        """The raw pymem handle; None if not attached."""
        return self._pm

    # ------------------------------------------------------------------
    # Process detection
    # ------------------------------------------------------------------

    def is_running(self) -> bool:
        """
        Check whether witcher3.exe appears in the system process list.
        Uses psutil — no handle needed, safe to call before attach().
        """
        target = self.process_name.lower()
        try:
            for proc in psutil.process_iter(["name"]):
                name = proc.info.get("name") or ""
                if name.lower() == target:
                    return True
            return False
        except Exception:
            return False

    # ------------------------------------------------------------------
    # Attach / detach
    # ------------------------------------------------------------------

    def attach(self) -> bool:
        """
        Open the game process for reading.

        pymem.Pymem() calls OpenProcess(PROCESS_VM_READ |
        PROCESS_QUERY_INFORMATION, ...) internally — no write flag.

        Returns True if the handle was successfully obtained.
        """
        if self.is_attached:
            return True

        try:
            self._pm = pymem.Pymem(self.process_name)
            log.info(
                "Attached to %s (PID %d).",
                self.process_name,
                self._pm.process_id,
            )
            return True

        except pymem.exception.ProcessNotFound:
            log.debug("Process '%s' not found.", self.process_name)
            self._pm = None
            return False

        except pymem.exception.CouldNotOpenProcess:
            log.error(
                "Could not open '%s' — try running as Administrator.",
                self.process_name,
            )
            self._pm = None
            return False

        except Exception as exc:
            log.error("Unexpected attach error: %s", exc)
            self._pm = None
            return False

    def detach(self) -> None:
        """Release the process handle."""
        if self._pm is not None:
            try:
                self._pm.close_process()
            except Exception:
                pass
            self._pm = None
            log.info("Detached from %s.", self.process_name)

    def check_still_running(self) -> bool:
        """
        Verify that the process we are attached to is still alive.
        Called each tick to detect game crashes or clean exits.
        """
        if not self.is_attached:
            return False
        # Cross-check the PID we hold against the live process list.
        try:
            target_pid = self._pm.process_id
            return psutil.pid_exists(target_pid)
        except Exception:
            return False
