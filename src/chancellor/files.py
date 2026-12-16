"""Writing small state files that other processes read at the same time (D-124).

The panel and the MCP server share the player's files. A write goes to a temporary file
of its own, so two writers never mix, and then replaces the target in one step, so a
reader sees the old text or the new one, never half.
"""

from __future__ import annotations

import os
import threading
import time
from pathlib import Path

_TRIES = 10
_WAIT = 0.03


def write_text(path: Path, text: str) -> None:
    """Replace ``path``'s text in one step, creating its folder.

    Windows refuses to replace a file another process has open for a moment, so it tries
    again for a third of a second.

    Raises:
        OSError: If the file cannot be written.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f"{path.name}.{os.getpid()}.{threading.get_ident()}.tmp")
    try:
        temporary.write_text(text, encoding="utf-8")
        for attempt in range(_TRIES):
            try:
                temporary.replace(path)
                return
            except PermissionError:
                if attempt == _TRIES - 1:
                    raise
                time.sleep(_WAIT)
    finally:
        temporary.unlink(missing_ok=True)
