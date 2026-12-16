"""Small state files written while another process reads them (D-124)."""

import threading
from pathlib import Path

import pytest

from chancellor.files import write_text


def test_writers_never_leave_half_a_file_or_a_temporary(tmp_path: Path):
    path = tmp_path / "state" / "a.json"
    texts = [str(n) * 5000 for n in range(6)]
    threads = [threading.Thread(target=write_text, args=(path, t)) for t in texts]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert path.read_text(encoding="utf-8") in texts
    assert [p.name for p in path.parent.iterdir()] == ["a.json"]


def test_a_busy_target_is_tried_again_then_reported(tmp_path: Path, monkeypatch):
    path = tmp_path / "a.json"
    replace, tries = Path.replace, []

    def busy(self, target):
        tries.append(1)
        if len(tries) < 3:
            raise PermissionError
        return replace(self, target)

    monkeypatch.setattr(Path, "replace", busy)
    write_text(path, "x")
    assert path.read_text(encoding="utf-8") == "x" and len(tries) == 3

    def never(self, target):
        raise PermissionError

    monkeypatch.setattr(Path, "replace", never)
    monkeypatch.setattr("chancellor.files._WAIT", 0)
    with pytest.raises(PermissionError):
        write_text(path, "y")
    assert path.read_text(encoding="utf-8") == "x"
