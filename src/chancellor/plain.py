"""Plain values from the structured results, for JSON (D-107).

The tools build dataclasses (``WarCheck``, ``WorldOverview``, ``Briefing``...) and render
them to Markdown for the model; :func:`to_plain` turns the same objects into dicts and
lists, so the CLI's ``--json`` and any other consumer read the data itself rather than
parse the text.
"""

from __future__ import annotations

import dataclasses
from enum import Enum
from pathlib import Path
from typing import Any


def to_plain(value: Any) -> Any:  # noqa: PLR0911 - one branch per kind of value
    """Dicts, lists, strings, numbers, booleans and ``None`` only.

    Dataclasses become dicts of their fields (and of their read-only properties named in
    a ``PLAIN_PROPERTIES`` class attribute), sets sorted lists, tuples lists, paths and
    enums strings. Anything else unknown (a lazy save block) becomes ``None``.
    """
    if value is None or isinstance(value, bool | int | float | str):
        return value
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        found = {f.name: to_plain(getattr(value, f.name)) for f in dataclasses.fields(value)}
        for name in getattr(type(value), "PLAIN_PROPERTIES", ()):
            found[name] = to_plain(getattr(value, name))
        return found
    if isinstance(value, dict):
        return {str(k): to_plain(v) for k, v in value.items()}
    if isinstance(value, set | frozenset):
        return sorted((to_plain(v) for v in value), key=str)
    if isinstance(value, list | tuple):
        return [to_plain(v) for v in value]
    if isinstance(value, Path | Enum):
        return str(value.value if isinstance(value, Enum) else value)
    return None
