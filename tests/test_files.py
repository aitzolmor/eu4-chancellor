"""The state files several programs share: whole, in turns, never erased (D-124, D-125)."""

import subprocess
import sys
import threading
from pathlib import Path

import pytest

from chancellor.app.state import load_overlay_side, save_overlay_side, save_panel_language
from chancellor.context.act import Action, ActionStore
from chancellor.files import load_json, locked, set_aside_files, state_dir, write_text
from chancellor.player.context import (
    PlayerContextStore,
    SaveKey,
    render_context,
    unreadable_files,
)
from chancellor.player.journal import JournalStore

KEY = SaveKey("id-1", "HAB", "1500.1.1")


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


def test_a_change_waits_for_another_programs(tmp_path: Path):
    path = tmp_path / "a.json"
    code = (
        "import sys; from pathlib import Path; from chancellor.files import locked\n"
        "with locked(Path(sys.argv[1])): print('held', flush=True); sys.stdin.read()"
    )
    holder = subprocess.Popen(
        [sys.executable, "-c", code, str(path)],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
    )
    try:
        assert holder.stdout.readline().strip() == "held"
        with pytest.raises(TimeoutError, match="still writing a.json"), locked(path, 0.2):
            pass
        holder.kill()  # a program that dies frees the file
        holder.wait()
        with locked(path, 5), locked(path, 5):  # and a thread may take it twice
            pass
    finally:
        holder.kill()
        holder.communicate()


def test_programs_writing_at_once_lose_nothing(tmp_path: Path):
    path = tmp_path / "player_context.json"
    code = (
        "import sys; from pathlib import Path\n"
        "from chancellor.player.context import PlayerContextStore, SaveKey\n"
        "store = PlayerContextStore(Path(sys.argv[1]))\n"
        "for n in range(15):\n"
        "    store.add(SaveKey('id-1', 'HAB', '1500.1.1'), 'note', f'{sys.argv[2]} {n}')"
    )
    writers = [
        subprocess.Popen([sys.executable, "-c", code, str(path), name]) for name in ("a", "b", "c")
    ]
    assert [w.wait(60) for w in writers] == [0, 0, 0]
    entries = PlayerContextStore(path).view(KEY).campaign.entries
    assert {e.text for e in entries} == {f"{w} {n}" for w in "abc" for n in range(15)}
    assert len({e.id for e in entries}) == 45


@pytest.mark.parametrize("damage", ['{"campaigns": [', "", "[]", '{"campaigns": [{"entries": 3}]}'])
def test_a_damaged_context_is_set_aside_and_the_last_good_one_used(tmp_path: Path, damage: str):
    path = tmp_path / "player_context.json"
    store = PlayerContextStore(path)
    store.add(KEY, "goal", "Take Naples")
    store.add(KEY, "goal", "Take Venice")  # the backup is the file before this change
    path.write_text(damage, encoding="utf-8")
    assert [e.text for e in store.view(KEY).campaign.entries] == ["Take Naples"]
    (aside,) = set_aside_files(path)
    assert aside.read_text(encoding="utf-8") == damage
    text = render_context(store.view(KEY), KEY, "Austria", set_aside=unreadable_files(path))
    assert "**Tell the player:**" in text and aside.name in text
    store.add(KEY, "goal", "Take Milan")
    assert [e.text for e in store.view(KEY).campaign.entries] == ["Take Naples", "Take Milan"]
    assert len(set_aside_files(path)) == 1


def test_without_a_backup_the_damaged_file_is_still_kept(tmp_path: Path):
    path = tmp_path / "journal.json"
    path.write_text('{"k": [{"date": "1500.1.1"', encoding="utf-8")
    assert JournalStore(path).record("k", {"date": "1501.1.1"}) is True
    (aside,) = set_aside_files(path)
    assert "1500.1.1" in aside.read_text(encoding="utf-8")


def test_a_file_the_system_refuses_is_not_taken_for_an_empty_one(tmp_path: Path, monkeypatch):
    path = tmp_path / "player_context.json"
    store = PlayerContextStore(path)
    store.add(KEY, "goal", "Take Naples")
    before = path.read_bytes()
    read = Path.read_text

    def refuse(self, *args, **kwargs):
        if self == path:
            raise PermissionError
        return read(self, *args, **kwargs)

    monkeypatch.setattr("chancellor.files._WAIT", 0)
    with monkeypatch.context() as patch:
        patch.setattr(Path, "read_text", refuse)
        with pytest.raises(PermissionError):
            store.add(KEY, "goal", "Take Venice")
    assert path.read_bytes() == before and not set_aside_files(path)


def test_prepared_actions_and_the_app_state_survive_damage(tmp_path: Path):
    store = ActionStore(tmp_path / "actions.json")
    for _ in range(2):
        store.add(Action(0, "raise_stability", None, "Raise stability", "HAB", "1500.1.1", {}))
    store.path.write_text('[{"id": 1, "new": 2}]', encoding="utf-8")  # another version's
    assert [a.id for a in store.all()] == [1]
    save_overlay_side("left")
    save_panel_language("es")
    (state_dir() / "state.json").write_text("{", encoding="utf-8")
    assert load_overlay_side() == "left"


def test_a_missing_file_is_empty_and_creates_nothing(tmp_path: Path):
    assert load_json(tmp_path / "a.json", list, lambda: ["none"]) == ["none"]
    assert list(tmp_path.iterdir()) == []
