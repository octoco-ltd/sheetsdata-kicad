"""The plugin's settings: the key, and the library used last.

They are kept where KiCad keeps its plugins' settings, outside the plugin, so an
update leaves them. The file can be read by this user alone.
"""

from __future__ import annotations

import json
import os
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from . import IDENTIFIER

__all__ = ["Settings", "load", "save", "settings_file"]


@dataclass
class Settings:
    #: Never printed: not by ``repr`` either.
    key: str = field(default="", repr=False)
    last_library: str = ""


def settings_file(kicad: Path) -> Path:
    return kicad / "plugins" / IDENTIFIER / "settings.json"


def load(kicad: Path) -> Settings:
    try:
        kept = json.loads(settings_file(kicad).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return Settings()
    if not isinstance(kept, dict):
        return Settings()
    return Settings(str(kept.get("key") or ""), str(kept.get("last_library") or ""))


def save(kicad: Path, settings: Settings) -> None:
    file = settings_file(kicad)
    file.parent.mkdir(parents=True, exist_ok=True)
    # mkstemp makes a file that only this user can read, before the key is in it.
    handle, name = tempfile.mkstemp(prefix=".settings.", dir=str(file.parent))
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as new:
            json.dump({"key": settings.key, "last_library": settings.last_library}, new, indent=1)
        os.replace(name, file)
    finally:
        if os.path.exists(name):
            os.unlink(name)
