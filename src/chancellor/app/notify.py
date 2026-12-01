"""Windows notifications for what the player should not miss (D-106).

A fired watch or the autonomous mode stopping is shown in the panel, with a dot on the
floating icon or a flashing taskbar button (D-042); a notification reaches the player
when the panel is out of sight. It needs no extra package: PowerShell shows it through
Windows' own toast API, under PowerShell's name (an app id of the Chancellor's own would
need a registered Start menu shortcut with that id). Elsewhere, or when PowerShell is
missing, nothing happens.
"""

from __future__ import annotations

import subprocess
import sys
from xml.sax.saxutils import escape

APP_ID = "{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\\WindowsPowerShell\\v1.0\\powershell.exe"
_RUNTIME = ", ContentType = WindowsRuntime] | Out-Null"
_MANAGER = "Windows.UI.Notifications.ToastNotificationManager"
_SCRIPT = "\n".join(
    [
        f"[{_MANAGER}, Windows.UI.Notifications{_RUNTIME}",
        f"[Windows.Data.Xml.Dom.XmlDocument, Windows.Data.Xml.Dom.XmlDocument{_RUNTIME}",
        "$xml = New-Object Windows.Data.Xml.Dom.XmlDocument",
        "$xml.LoadXml('{xml}')",
        "$toast = New-Object Windows.UI.Notifications.ToastNotification $xml",
        f"[{_MANAGER}]::CreateToastNotifier('{{app}}').Show($toast)",
    ]
)


def toast_xml(title: str, text: str) -> str:
    """The toast's XML, the texts escaped."""
    return (
        "<toast><visual><binding template='ToastGeneric'>"
        f"<text>{escape(title)}</text><text>{escape(text)}</text>"
        "</binding></visual></toast>"
    )


def script(title: str, text: str) -> str:
    """The PowerShell that shows the notification (single quotes doubled for its strings)."""
    xml = toast_xml(title, text).replace("'", "''")
    return _SCRIPT.replace("{xml}", xml).replace("{app}", APP_ID)


def notify(title: str, text: str) -> bool:
    """Show a Windows notification without waiting for it; whether one was started."""
    if sys.platform != "win32":
        return False
    try:
        subprocess.Popen(  # noqa: S603 - a fixed program; the texts are escaped
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", script(title, text)],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except OSError:
        return False
    return True
