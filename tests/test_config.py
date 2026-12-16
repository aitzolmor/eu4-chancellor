from pathlib import Path

from chancellor.config import load_settings


def test_reads_values_from_dotenv(tmp_path: Path, monkeypatch):
    for key in ("EU4_SAVE_DIR", "EU4_GAME_DIR", "EU4_LANGUAGE"):
        monkeypatch.delenv(key, raising=False)
    env = tmp_path / ".env"
    env.write_text(
        '# comment\nEU4_SAVE_DIR="/saves"\nEU4_GAME_DIR=/games/eu4\nEU4_LANGUAGE=french\n',
        encoding="utf-8",
    )

    settings = load_settings(env)

    assert settings.save_dir == Path("/saves")
    assert settings.game_dir == Path("/games/eu4")
    assert settings.language == "french"


def test_environment_overrides_dotenv(tmp_path: Path, monkeypatch):
    env = tmp_path / ".env"
    env.write_text("EU4_LANGUAGE=french\n", encoding="utf-8")
    monkeypatch.setenv("EU4_LANGUAGE", "german")

    assert load_settings(env).language == "german"


def test_missing_values_are_none(tmp_path: Path, monkeypatch):
    for key in ("EU4_SAVE_DIR", "EU4_GAME_DIR", "EU4_LANGUAGE"):
        monkeypatch.delenv(key, raising=False)

    settings = load_settings(tmp_path / "missing.env")

    assert settings.save_dir is None
    assert settings.game_dir is None
    assert settings.language is None


def test_auto_dock_and_notifications_can_be_turned_off(tmp_path, monkeypatch):
    for key in ("CHANCELLOR_AUTO_DOCK", "CHANCELLOR_NOTIFICATIONS"):
        monkeypatch.delenv(key, raising=False)
    env = tmp_path / ".env"
    env.write_text("CHANCELLOR_AUTO_DOCK=0\n", "utf-8")
    settings = load_settings(env)
    assert settings.auto_dock is False and settings.notifications is True


def test_a_byte_order_mark_does_not_hide_the_first_setting(tmp_path: Path, monkeypatch):
    monkeypatch.delenv("EU4_LANGUAGE", raising=False)
    dotenv = tmp_path / ".env"
    dotenv.write_text("EU4_LANGUAGE=french\n", encoding="utf-8-sig")  # as Notepad saves it
    assert load_settings(dotenv).language == "french"
