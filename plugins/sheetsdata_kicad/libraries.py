"""The user's symbol libraries: which there are, and adding one symbol to one.

What is on the user's disk stays theirs. A symbol is added to the library they
chose and nothing else in it changes; one with the same name is never replaced;
a copy of the file is made first; and the new file takes the old one's place in
one step, so there is never half a library. The library table, KiCad's list of
libraries, gets one line more when a new library is made, after a copy of it too.
KiCad's own libraries and those of its content manager are not offered.
"""

from __future__ import annotations

import os
import re
import shutil
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path
from typing import List, Mapping, Optional, Tuple

from .sexpr import FormatError, Item, children, inserted, parse, quoted

__all__ = ["Added", "Library", "LibraryError", "Places", "add_symbol", "find_places"]

TABLE = "sym-lib-table"
NEW_LIBRARY = "SheetsData"
BACKUPS = "sheetsdata-backups"
#: The format KiCad 6 wrote its libraries in. Older ones it converts itself.
_OLDEST_FORMAT = 20211014
_MOST_NESTED = 5


class LibraryError(Exception):
    """Nothing was changed, and why."""


@dataclass(frozen=True)
class Library:
    """A symbol library to add to, or one to be made (``new``)."""

    name: str
    path: Path
    #: "project" or "global".
    scope: str
    #: The table that gets a line for it when it is new.
    table: Path
    new: bool = False

    @property
    def label(self) -> str:
        kind = "This project" if self.scope == "project" else "All projects"
        return f"{kind}: {self.name}" + (" (new library)" if self.new else "")


@dataclass(frozen=True)
class Places:
    """Where KiCad keeps the user's libraries."""

    libraries: Tuple[Library, ...]
    project: Optional[Path]
    settings: Path


@dataclass(frozen=True)
class Added:
    library: Library
    symbol: str
    backups: Tuple[Path, ...]


# ---------------------------------------------------------------------------
# Finding them
# ---------------------------------------------------------------------------


def find_places(env: Mapping[str, str], plugin: Path, home: Optional[Path] = None) -> Places:
    """KiCad starts the plugin with its own variables: the open project's folder
    (``KIPRJMOD``) and where its own libraries are."""
    settings = _settings_folder(env, plugin, home or Path.home())
    project = Path(env["KIPRJMOD"]) if env.get("KIPRJMOD") else None
    if project is not None and not project.is_dir():
        project = None
    found: List[Library] = []
    if project is not None:
        table = project / TABLE
        mine = _of_table(table, "project", env, [])
        found += mine if _taken(mine, table) else [_new(project, "project", table), *mine]
    table = settings / TABLE
    shared = _of_table(table, "global", env, [])
    if table.is_file() and not _taken(shared, table):
        folder = _user_folder(env, plugin, settings, home or Path.home()) / "symbols"
        shared = [_new(folder, "global", table), *shared]
    return Places(tuple(found + shared), project, settings)


def _new(folder: Path, scope: str, table: Path) -> Library:
    return Library(NEW_LIBRARY, folder / f"{NEW_LIBRARY}.kicad_sym", scope, table, new=True)


def _taken(libraries: List[Library], table: Path) -> bool:
    if any(library.name == NEW_LIBRARY for library in libraries):
        return True
    return NEW_LIBRARY in {row.get("name") for row in _rows(table)}


def _settings_folder(env: Mapping[str, str], plugin: Path, home: Path) -> Path:
    if env.get("KICAD_CONFIG_HOME"):
        base = Path(env["KICAD_CONFIG_HOME"])
    elif os.name == "nt":
        base = Path(env.get("APPDATA") or home / "AppData" / "Roaming") / "kicad"
    elif (home / "Library" / "Preferences").is_dir():
        base = home / "Library" / "Preferences" / "kicad"
    else:
        base = Path(env.get("XDG_CONFIG_HOME") or home / ".config") / "kicad"
    version = _version(env, plugin)
    if version and (base / version).is_dir():
        return base / version
    folders = [f for f in base.glob("*.*") if re.fullmatch(r"\d+\.\d+", f.name) and f.is_dir()]
    if version:
        same = [f for f in folders if f.name.split(".")[0] == version.split(".")[0]]
        folders = same or folders
    return max(folders, key=lambda f: tuple(map(int, f.name.split(".")))) if folders else base


def _version(env: Mapping[str, str], plugin: Path) -> Optional[str]:
    """The KiCad this runs in: by the folder it installed the plugin in, else by the
    names of its variables ("KICAD10_SYMBOL_DIR")."""
    for part in reversed(plugin.parts):
        if re.fullmatch(r"\d{1,2}\.\d{1,2}", part):
            return part
    majors = [int(m[1]) for name in env if (m := re.match(r"KICAD(\d+)_\w+$", name))]
    return f"{max(majors)}.0" if majors else None


def _user_folder(env: Mapping[str, str], plugin: Path, settings: Path, home: Path) -> Path:
    """The folder of the user's own KiCad files, beside the installed add-ons."""
    for name, folder in env.items():
        if re.match(r"KICAD\d+_3RD_PARTY$", name) and folder:
            return Path(folder).parent
    if env.get("KICAD_DOCUMENTS_HOME"):
        return Path(env["KICAD_DOCUMENTS_HOME"]) / "kicad" / settings.name
    return home / "Documents" / "KiCad" / settings.name


def _of_table(
    table: Path, scope: str, env: Mapping[str, str], above: List[Path], first: Optional[Path] = None
) -> List[Library]:
    """The libraries of a table, and of the tables in it, that a symbol can go into."""
    if table in above or len(above) >= _MOST_NESTED:
        return []
    found = []
    for row in _rows(table):
        path = _expanded(row.get("uri", ""), env)
        if path is None or "disabled" in row or _is_kicads(path, env):
            continue
        if row.get("type") == "Table":
            found += _of_table(path, scope, env, [*above, table], first or table)
        elif row.get("type") == "KiCad" and path.suffix == ".kicad_sym" and path.is_file():
            if os.access(path, os.W_OK):
                found.append(Library(row.get("name", path.stem), path, scope, first or table))
    return found


def _rows(table: Path) -> List[dict]:
    try:
        whole = parse(table.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, FormatError):
        return []
    rows = []
    for entry in whole[1:]:
        if isinstance(entry, list) and entry and entry[0] == "lib":
            fields = [f for f in entry[1:] if isinstance(f, list) and f]
            rows.append({str(f[0]): str(f[1]) if len(f) > 1 else "" for f in fields})
    return rows


def _expanded(uri: str, env: Mapping[str, str]) -> Optional[Path]:
    def put(match: "re.Match[str]") -> str:
        name = match[1] or match[2]
        if not env.get(name):
            raise KeyError(name)
        return env[name]

    try:
        path = re.sub(r"\$\{(\w+)\}|\$\((\w+)\)", put, uri)
    except KeyError:
        return None
    return Path(path) if path and "://" not in path else None


def _is_kicads(path: Path, env: Mapping[str, str]) -> bool:
    """Whether a path is within what KiCad or its content manager installs and
    replaces with its own next version."""
    ours = [
        folder
        for name, value in env.items()
        if re.match(r"KICAD\d*_(?:SYMBOL_DIR|3RD_PARTY|TEMPLATE_DIR)$", name)
        for folder in value.split(os.pathsep)
        if folder
    ]
    where = os.path.realpath(path)
    return any(where.startswith(os.path.join(os.path.realpath(folder), "")) for folder in ours)


# ---------------------------------------------------------------------------
# Adding to one
# ---------------------------------------------------------------------------


def the_symbol(answer: str) -> Tuple[str, str]:
    """The one symbol of a library text, and its name."""
    try:
        kind, items, _closing = children(answer)
    except FormatError as exc:
        raise LibraryError(f"The symbol that came back is not whole: {exc}.") from None
    symbols = [item for item in items if item.kind == "symbol"]
    if kind != "kicad_symbol_lib" or len(symbols) != 1 or not symbols[0].name:
        raise LibraryError("What came back is not a library with one symbol.")
    return answer[symbols[0].start : symbols[0].end], symbols[0].name


def add_symbol(library: Library, answer: str, *, now: Optional[float] = None) -> Added:
    """Puts the symbol of ``answer``, a library text, into ``library``."""
    symbol, name = the_symbol(answer)
    stamp = time.strftime("%Y%m%d-%H%M%S", time.localtime(now))
    backups: List[Path] = []
    path = Path(os.path.realpath(library.path))
    if path.exists():
        before = _read(path)
        after = _with_symbol(before, symbol, name, library.name)
        backups.append(_backup(path, stamp))
        _replace(path, before, after)
    elif library.new:
        path.parent.mkdir(parents=True, exist_ok=True)
        _replace(path, None, answer if answer.endswith("\n") else answer + "\n")
    else:
        raise LibraryError(f"The library {library.path} is no longer there.")
    if library.new:
        table = Path(os.path.realpath(library.table))
        row = _row_for(library)
        if table.exists():
            before = _read(table)
            try:
                after = inserted(before, row)
            except FormatError as exc:
                raise LibraryError(
                    f"The symbol is in {path}, but KiCad's list of libraries, {table}, could not "
                    f"be read ({exc}). Add the library under Preferences > Manage Symbol Libraries."
                ) from None
            backups.append(_backup(table, stamp))
            _replace(table, before, after)
        else:
            _replace(table, None, f"(sym_lib_table\n  (version 7)\n{row}\n)\n")
    return Added(library, name, tuple(backups))


def _with_symbol(before: str, symbol: str, name: str, library: str) -> str:
    try:
        kind, items, _closing = children(before)
    except FormatError as exc:
        raise LibraryError(f"The library {library} could not be read: {exc}.") from None
    if kind != "kicad_symbol_lib":
        raise LibraryError(f"The library {library} is not a symbol library of KiCad 6 or later.")
    version = next((i.name for i in items if i.kind == "version"), "")
    if not version.isdigit() or int(version) < _OLDEST_FORMAT:
        raise LibraryError(
            f"The library {library} is in an older format. Open it in KiCad's symbol editor and "
            "save it once, then try again."
        )
    if any(item.kind == "symbol" and item.name == name for item in items):
        raise LibraryError(
            f"The library {library} already has a symbol {name}. It was left as it is: delete or "
            "rename it in the symbol editor first if you want this one."
        )
    after = inserted(before, "  " + symbol)
    _holds_all(before, items, after, name)
    return after


def _holds_all(before: str, items: List[Item], after: str, name: str) -> None:
    """The new text has all of the old one, unchanged, and the symbol."""
    _kind, now, _closing = children(after)
    old = [before[i.start : i.end] for i in items]
    if [after[i.start : i.end] for i in now[:-1]] != old or now[-1].name != name:
        raise LibraryError("The library could not be added to without changing it.")


def _row_for(library: Library) -> str:
    uri = str(library.path)
    if library.scope == "project":
        uri = "${KIPRJMOD}/" + library.path.name
    fields = (
        ("name", library.name),
        ("type", "KiCad"),
        ("uri", uri.replace("\\", "/")),
        ("options", ""),
        ("descr", "Symbols from the makers' datasheets, by SheetsData"),
    )
    return "  (lib " + " ".join(f"({key} {quoted(text)})" for key, text in fields) + ")"


def _read(path: Path) -> str:
    try:
        with open(path, encoding="utf-8", newline="") as file:
            return file.read()
    except (OSError, UnicodeDecodeError) as exc:
        raise LibraryError(f"{path} could not be read: {type(exc).__name__}.") from None


def _backup(path: Path, stamp: str) -> Path:
    """A copy of the file in a folder beside it, under a name no copy has."""
    folder = path.parent / BACKUPS
    try:
        folder.mkdir(exist_ok=True)
        for number in range(1000):
            again = f"-{number}" if number else ""
            copy = folder / f"{path.name}.{stamp}{again}.bak"
            if not copy.exists():
                shutil.copy2(path, copy)
                return copy
    except OSError as exc:
        raise LibraryError(f"No copy of {path} could be made ({exc.strerror}).") from None
    raise LibraryError(f"No copy of {path} could be made.")


def _replace(path: Path, before: Optional[str], after: str) -> None:
    """Writes a file in one step, unless it changed since it was read."""
    handle, name = tempfile.mkstemp(prefix=f".{path.name}.", dir=str(path.parent))
    try:
        with os.fdopen(handle, "w", encoding="utf-8", newline="") as file:
            file.write(after)
            file.flush()
            os.fsync(file.fileno())
        if before is None:
            if path.exists():
                raise LibraryError(f"{path} was made by something else meanwhile. Try again.")
            os.chmod(name, 0o666 & ~_umask())
        else:
            if _read(path) != before:
                raise LibraryError(f"{path} was changed by something else meanwhile. Try again.")
            shutil.copymode(path, name)
        os.replace(name, path)
    except OSError as exc:
        raise LibraryError(f"{path} could not be written ({exc.strerror}).") from None
    finally:
        if os.path.exists(name):
            os.unlink(name)


def _umask() -> int:
    mask = os.umask(0)
    os.umask(mask)
    return mask
