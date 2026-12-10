"""Move a folder to the Recycle Bin, never deleting it for good without Windows asking first.

A folder bigger than the Recycle Bin can hold is deleted permanently by most "move to trash"
helpers, silently. On Windows this uses the shell's own delete with "allow undo" and "warn
before a permanent delete", so Windows asks in that case and the user can say no.
"""

import ctypes
import os
from pathlib import Path
from typing import Optional

FO_DELETE = 3
FOF_NOCONFIRMATION = 0x0010  # our own dialog already asked
FOF_ALLOWUNDO = 0x0040  # to the Recycle Bin
FOF_NOERRORUI = 0x0400
FOF_WANTNUKEWARNING = 0x4000  # ...but ask before deleting for good (too big for the Recycle Bin)


def move_to_recycle_bin(path: Path, hwnd: int = 0) -> Optional[bool]:
    """True: moved (or the user allowed a permanent delete); False: failed or the user said no.
    None: not Windows, use Qt's move to trash instead."""
    if os.name != "nt":
        return None
    from ctypes import wintypes

    class SHFILEOPSTRUCTW(ctypes.Structure):
        _fields_ = [
            ("hwnd", wintypes.HWND),
            ("wFunc", wintypes.UINT),
            ("pFrom", wintypes.LPCWSTR),
            ("pTo", wintypes.LPCWSTR),
            ("fFlags", ctypes.c_uint16),
            ("fAnyOperationsAborted", wintypes.BOOL),
            ("hNameMappings", ctypes.c_void_p),
            ("lpszProgressTitle", wintypes.LPCWSTR),
        ]

    op = SHFILEOPSTRUCTW()
    op.hwnd = hwnd
    op.wFunc = FO_DELETE
    op.pFrom = str(Path(path).resolve()) + "\0"  # the list ends with a second NUL
    op.fFlags = FOF_ALLOWUNDO | FOF_NOCONFIRMATION | FOF_WANTNUKEWARNING | FOF_NOERRORUI
    try:
        result = ctypes.windll.shell32.SHFileOperationW(ctypes.byref(op))
    except (AttributeError, OSError):
        return False
    return result == 0 and not op.fAnyOperationsAborted and not Path(path).exists()
