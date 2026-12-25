"""KiCad's file format, as far as this plugin needs it.

A library is never written anew from what was understood of it. Something is
put in at one place of the text and every other byte stays, so what this
module does not know is kept as it is.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Iterator, List, Optional, Tuple, Union

__all__ = ["FormatError", "Item", "children", "inserted", "parse", "quoted", "value"]

_TOKEN = re.compile(r'\s+|"(?:[^"\\]|\\.)*"|[()]|[^\s()"]+', re.DOTALL)
_DEEPEST = 200


class FormatError(ValueError):
    """The text is not a whole KiCad file."""


Node = List[Union[str, "Node"]]  # type: ignore[misc]


def _tokens(text: str) -> Iterator[Tuple[int, int, str]]:
    at = 0
    while at < len(text):
        match = _TOKEN.match(text, at)
        if match is None:
            raise FormatError("a quote is not closed")
        at = match.end()
        if not match[0].isspace():
            yield match.start(), at, match[0]


def value(token: str) -> str:
    """A token as it reads: a string without its quotes and escapes."""
    if not token.startswith('"'):
        return token
    escapes = {"n": "\n", "t": "\t", "r": "\r"}
    return re.sub(r"\\(.)", lambda m: escapes.get(m[1], m[1]), token[1:-1], flags=re.DOTALL)


def quoted(text: str) -> str:
    """Text as a string of a KiCad file."""
    escaped = text.replace("\\", "\\\\").replace('"', '\\"')
    return '"' + escaped.replace("\r", "").replace("\n", "\\n") + '"'


@dataclass(frozen=True)
class Item:
    """A list inside a file's one outermost list, and where it stands."""

    start: int
    end: int
    kind: str
    #: Its first value: a symbol's name.
    name: str


def children(text: str) -> Tuple[str, List[Item], int]:
    """The kind of a file, the lists in it, and where its closing bracket stands."""
    kind: Optional[str] = None
    items: List[Item] = []
    depth = begin = 0
    said: List[str] = []
    closed: Optional[int] = None
    for start, end, token in _tokens(text):
        if closed is not None:
            raise FormatError("something stands behind its last bracket")
        if token == "(":
            depth += 1
            if depth > _DEEPEST:
                raise FormatError("too many brackets inside each other")
            if depth == 2:
                begin, said = start, []
        elif token == ")":
            depth -= 1
            if depth == 1:
                items.append(Item(begin, end, *(said + ["", ""])[:2]))
            if depth == 0:
                closed = start
        elif depth == 0:
            raise FormatError("it does not begin with a bracket")
        elif depth == 1 and kind is None:
            kind = token
        elif depth == 2 and len(said) < 2:
            said.append(value(token))
    if closed is None or kind is None:
        raise FormatError("its last bracket is missing")
    return kind, items, closed


def parse(text: str) -> Node:
    """A whole list as nested lists of values. For short texts."""
    stack: List[Node] = [[]]
    for _start, _end, token in _tokens(text):
        if token == "(":
            if len(stack) > _DEEPEST:
                raise FormatError("too many brackets inside each other")
            stack.append([])
        elif token == ")":
            if len(stack) < 2:
                raise FormatError("a bracket too many")
            done = stack.pop()
            stack[-1].append(done)
        else:
            stack[-1].append(value(token))
    if len(stack) != 1 or len(stack[0]) != 1 or not isinstance(stack[0][0], list):
        raise FormatError("it is not one list")
    return stack[0][0]


def inserted(text: str, item: str) -> str:
    """``text`` with one more list before its last bracket, on lines of its own and
    with the line ends the text has."""
    _kind, _items, closing = children(text)
    newline = "\r\n" if "\r\n" in text else "\n"
    before = text[:closing].rstrip(" \t")
    if not before.endswith("\n"):
        before += newline
    lines = item.replace("\r\n", "\n").strip("\n").split("\n")
    return before + newline.join(lines) + newline + text[closing:]
