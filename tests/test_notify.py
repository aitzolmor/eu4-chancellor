"""Windows notifications (D-106)."""

from chancellor.app import notify


def test_the_texts_are_escaped_for_the_xml_and_powershell():
    xml = notify.toast_xml("A & B", "<5 ducats>")
    assert "<text>A &amp; B</text><text>&lt;5 ducats&gt;</text>" in xml
    script = notify.script("It's", "done")
    assert "<text>It''s</text>" in script  # a single quote doubled inside '...'
    assert "CreateToastNotifier('{1AC14E77" in script


def test_nothing_happens_outside_windows(monkeypatch):
    monkeypatch.setattr(notify.sys, "platform", "linux")
    assert notify.notify("title", "text") is False
