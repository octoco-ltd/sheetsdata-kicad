"""KiCad's own symbol for a part, in the library this KiCad came with.

Where SheetsData gives no symbol of its own it may name KiCad's, and say whether its
pins agree with the datasheet. That was compared with one release of KiCad's libraries;
the copy on this computer may be of another. So its pins are read here, and one value
for them is held against the value of those that were compared. Nothing is written.
"""

from __future__ import annotations

import hashlib
import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Tuple

from .service import Pin, Suggested
from .sexpr import FormatError, children, parse

__all__ = ["OwnCopy", "look_up"]

SAME, OTHER, ABSENT = "same", "other", "absent"
_MOST_PARENTS = 4


@dataclass(frozen=True)
class OwnCopy:
    """The symbol as this KiCad has it: with the pins that were compared (``same``),
    with others (``other``), or not at all (``absent``)."""

    state: str
    pins: Tuple[Pin, ...] = ()


def look_up(suggested: Suggested, env: Mapping[str, str]) -> OwnCopy:
    library, _colon, name = suggested.symbol.partition(":")
    if not re.fullmatch(r"[\w.+-]+", library) or not name:
        return OwnCopy(ABSENT)
    for folder in _folders(env):
        node = _with_pins(folder, library, name)
        if node is not None:
            found = _pins(node[2:])
            state = SAME if _fingerprint(found) == suggested.pins else OTHER
            return OwnCopy(state, tuple(found.values()))
    return OwnCopy(ABSENT)


def _folders(env: Mapping[str, str]) -> List[Path]:
    """Where KiCad's own symbols are, by the variables it starts a plugin with; the
    newest first."""
    named = [
        (int(match[1]), Path(folder))
        for variable, value in env.items()
        if (match := re.fullmatch(r"KICAD(\d+)_SYMBOL_DIR", variable))
        for folder in value.split(os.pathsep)
        if folder
    ]
    return [folder for _major, folder in sorted(named, key=lambda n: -n[0]) if folder.is_dir()]


def _with_pins(folder: Path, library: str, name: str) -> Optional[List[Any]]:
    """The symbol, or the one it is made from ("extends"), which has the pins."""
    for _parent in range(_MOST_PARENTS):
        node = _symbol(folder, library, name)
        if node is None or _pins(node[2:]):
            return node
        above = next((f[1] for f in node if isinstance(f, list) and f and f[0] == "extends"), None)
        if above is None:
            return None
        name = above
    return None


def _symbol(folder: Path, library: str, name: str) -> Optional[List[Any]]:
    """One symbol of a library: in a file for all of them, or in a folder with a file
    for each, as KiCad's developers keep them."""
    if re.search(r"[/\\]|^\.", name):
        return None
    for file in (folder / f"{library}.kicad_sym", folder / f"{library}.kicad_symdir" / f"{name}.kicad_sym"):
        try:
            text = file.read_text(encoding="utf-8")
            _kind, items, _closing = children(text)
        except (OSError, UnicodeDecodeError, FormatError):
            continue
        for item in items:
            if item.kind == "symbol" and item.name == name:
                return parse(text[item.start : item.end])
    return None


def _pins(node: List[Any]) -> Dict[str, Pin]:
    """The pins by number, those of all units."""
    found: Dict[str, Pin] = {}
    for part in node:
        if not isinstance(part, list) or not part:
            continue
        if part[0] == "symbol":
            found.update(_pins(part[2:]))
        elif part[0] == "pin" and len(part) > 2:
            said = {f[0]: str(f[1]) for f in part if isinstance(f, list) and len(f) > 1}
            if said.get("number"):
                pin = Pin(said["number"], said.get("name", ""), str(part[1]))
                found.setdefault(pin.number, pin)
    return found


def _fingerprint(pins: Mapping[str, Pin]) -> str:
    """As the service makes it: an amplifier's output has no name but what it does."""
    named = {n: p.name if p.name not in ("", "~") else f"({p.kind})" for n, p in pins.items()}
    text = "\n".join(f"{number}\t{name}" for number, name in sorted(named.items()))
    return hashlib.sha256(text.encode()).hexdigest()[:16]
