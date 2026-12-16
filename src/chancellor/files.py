"""The small state files the panel, the MCP server and the CLI share (D-124, D-125).

Three promises, for every file kept here:

* a write replaces the file in one step, so a reader sees the old text or the new one;
* a change that reads, edits and writes holds :func:`locked`, so two programs changing
  the same file take turns and neither loses the other's change;
* a file that cannot be understood is set aside, never overwritten, and the version
  before the last change (``.bak``) takes its place when there is one.
"""

from __future__ import annotations

import contextlib
import json
import os
import sys
import threading
import time
from collections.abc import Callable, Iterator
from datetime import datetime
from pathlib import Path
from typing import IO, Any, TypeVar

T = TypeVar("T")

_TRIES = 10
_WAIT = 0.03
LOCK_TIMEOUT = 10.0  # seconds to wait for another program's change
_SET_ASIDE = ".unreadable-"
# What reading a file of the wrong shape can raise: it counts as unreadable too.
_DAMAGED = (ValueError, TypeError, KeyError, AttributeError, RecursionError)


def state_dir() -> Path:
    """Folder holding the app's state (``CHANCELLOR_STATE_DIR`` overrides it)."""
    override = os.environ.get("CHANCELLOR_STATE_DIR")
    if override:
        return Path(override)
    if sys.platform == "win32":
        base = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
        return base / "eu4-chancellor"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "eu4-chancellor"
    base = Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local" / "state")
    return base / "eu4-chancellor"


# --- writing ------------------------------------------------------------------------------


def write_text(path: Path, text: str) -> None:
    """Replace ``path``'s text in one step, creating its folder.

    Raises:
        OSError: If the file cannot be written.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f"{path.name}.{os.getpid()}.{threading.get_ident()}.tmp")
    try:
        temporary.write_text(text, encoding="utf-8")
        _patiently(lambda: temporary.replace(path))
    finally:
        temporary.unlink(missing_ok=True)


def save_with_backup(path: Path, text: str) -> None:
    """Replace ``path``'s text, keeping what it said before in ``.bak``.

    Call it inside :func:`locked`, after :func:`load_json` has read the file: only a
    version that was understood becomes the backup.

    Raises:
        OSError: If either file cannot be written.
    """
    if path.is_file():
        write_text(_backup(path), _read(path))
    write_text(path, text)


# --- taking turns -------------------------------------------------------------------------


class _Lock:
    """One file's lock in this process: a thread's, and once held, the system's."""

    def __init__(self) -> None:
        self.thread = threading.RLock()
        self.depth = 0


_LOCKS: dict[str, _Lock] = {}
_LOCKS_GUARD = threading.Lock()


@contextlib.contextmanager
def locked(path: Path, timeout: float = LOCK_TIMEOUT) -> Iterator[None]:
    """Hold ``path`` for a change; other threads and programs wait their turn.

    The system's lock is on ``<name>.lock`` beside the file and ends with the program
    that holds it, so a crash never leaves the file locked. A thread may take the same
    lock again inside it.

    Raises:
        TimeoutError: If another program keeps it longer than ``timeout``.
        OSError: If the lock file cannot be made.
    """
    with _LOCKS_GUARD:
        lock = _LOCKS.setdefault(os.path.normcase(os.path.abspath(path)), _Lock())
    busy = f"Another Chancellor program is still writing {path.name}: try again."
    if not lock.thread.acquire(timeout=timeout):
        raise TimeoutError(busy)
    try:
        if lock.depth:
            lock.depth += 1
            try:
                yield
            finally:
                lock.depth -= 1
            return
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.with_name(f"{path.name}.lock").open("a+b") as file:
            deadline = time.monotonic() + timeout
            while not _try_lock(file):
                if time.monotonic() >= deadline:
                    raise TimeoutError(busy)
                time.sleep(_WAIT)
            lock.depth = 1
            try:
                yield
            finally:
                lock.depth = 0
                _unlock(file)
    finally:
        lock.thread.release()


if sys.platform == "win32":
    import msvcrt

    def _try_lock(file: IO[bytes]) -> bool:
        file.seek(0)
        try:
            msvcrt.locking(file.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            return False
        return True

    def _unlock(file: IO[bytes]) -> None:
        file.seek(0)
        msvcrt.locking(file.fileno(), msvcrt.LK_UNLCK, 1)

else:
    import fcntl

    def _try_lock(file: IO[bytes]) -> bool:
        try:
            fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            return False
        return True

    def _unlock(file: IO[bytes]) -> None:
        fcntl.flock(file, fcntl.LOCK_UN)


# --- reading ------------------------------------------------------------------------------


def load_json(path: Path, build: Callable[[Any], T], empty: Callable[[], T]) -> T:
    """Read a JSON file, setting it aside if it cannot be understood.

    Args:
        path: The file.
        build: Turns the parsed JSON into the result; raises ``ValueError`` (or the like)
            when it has the wrong shape.
        empty: The result when there is no file, or nothing could be recovered.

    Raises:
        OSError: If the file is there but the system will not let it be read or set
            aside. It must not pass for an empty one: the next write would erase it.
    """
    try:
        return build(json.loads(_read(path)))
    except FileNotFoundError:
        return empty()
    except _DAMAGED:
        pass
    with locked(path):
        try:  # another program may have put it right meanwhile
            return build(json.loads(_read(path)))
        except FileNotFoundError:
            return empty()
        except _DAMAGED:
            _patiently(lambda: path.replace(_aside(path)))
        try:
            text = _read(_backup(path))
            recovered = build(json.loads(text))
        except (OSError, *_DAMAGED):
            return empty()
        write_text(path, text)
        return recovered


def set_aside_files(path: Path) -> list[Path]:
    """Earlier versions of ``path`` that could not be read, oldest first."""
    return sorted(path.parent.glob(f"{path.stem}{_SET_ASIDE}*{path.suffix}"))


def _backup(path: Path) -> Path:
    return path.with_name(f"{path.name}.bak")


def _aside(path: Path) -> Path:
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    return path.with_name(f"{path.stem}{_SET_ASIDE}{stamp}{path.suffix}")


def _read(path: Path) -> str:
    return _patiently(lambda: path.read_text(encoding="utf-8-sig"))


def _patiently(action: Callable[[], T]) -> T:
    """Run ``action``, trying again for a third of a second while Windows refuses.

    Windows refuses to read or replace a file another program has open for a moment.
    """
    for _ in range(_TRIES - 1):
        try:
            return action()
        except PermissionError:
            time.sleep(_WAIT)
    return action()
