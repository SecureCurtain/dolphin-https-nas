#!/usr/bin/env python3
"""Cross-platform OS idle sleep / hibernation inhibitor (zero external dependencies)."""

import ctypes
import os
import platform
import shutil
import subprocess

_INHIBITOR_PROC: subprocess.Popen | None = None


def prevent_system_sleep() -> str:
    """Prevent OS idle sleep/hibernation while the NAS server is running."""
    global _INHIBITOR_PROC
    system = platform.system().lower()

    if system == "windows":
        # ES_CONTINUOUS (0x80000000) | ES_SYSTEM_REQUIRED (0x00000001)
        ES_CONTINUOUS = 0x80000000
        ES_SYSTEM_REQUIRED = 0x00000001
        res = ctypes.windll.kernel32.SetThreadExecutionState(ES_CONTINUOUS | ES_SYSTEM_REQUIRED)
        return "Windows SetThreadExecutionState active" if res else "Windows sleep inhibit failed"

    if system == "linux" and shutil.which("systemd-inhibit"):
        if _INHIBITOR_PROC is None or _INHIBITOR_PROC.poll() is not None:
            _INHIBITOR_PROC = subprocess.Popen(
                [
                    "systemd-inhibit",
                    "--what=idle:sleep",
                    "--who=DolphinNAS",
                    "--why=Serving active HTTPS NAS and WebDAV shares",
                    "--mode=block",
                    "sleep",
                    "infinity",
                ],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        return "Linux systemd-inhibit (idle:sleep) active"

    if system == "darwin" and shutil.which("caffeinate"):
        if _INHIBITOR_PROC is None or _INHIBITOR_PROC.poll() is not None:
            _INHIBITOR_PROC = subprocess.Popen(
                ["caffeinate", "-s", "-w", str(os.getpid())],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        return "macOS caffeinate (-s) active"

    return "Sleep inhibitor unavailable on this OS"
