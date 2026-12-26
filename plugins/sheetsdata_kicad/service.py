"""Asking SheetsData for a part's symbol, over its public MCP endpoint.

What leaves this computer is the part number, the key if there is one, and
this plugin's and KiCad's version. Nothing of the project does.
"""

from __future__ import annotations

import http.client
import json
import re
import socket
import ssl
import sys
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Any, Dict, List, Mapping, Optional, Tuple
from urllib.parse import urlsplit

from . import VERSION
from .sexpr import FormatError, parse

__all__ = ["KEYS_PAGE", "Answer", "Pin", "Refusal", "Suggested", "ask", "clean_key", "pins_of"]

ENDPOINT = "https://mcp.sheetsdata.com/mcp"
KEYS_PAGE = "https://sheetsdata.com/dashboard/keys"
#: A symbol is read off the datasheet's page while the caller waits.
TIMEOUT_S = 90.0
_LARGEST_ANSWER = 4 << 20
_LOOPBACK = ("127.0.0.1", "::1", "localhost")


@dataclass(frozen=True)
class Pin:
    number: str
    name: str
    kind: str


@dataclass(frozen=True)
class Answer:
    """The symbol, and what the reader must know about it."""

    part: str
    maker: str
    package: str
    #: What in the datasheet says so: "ordering table TLV3501AIDR, p.19".
    package_by: str
    #: Whose datasheet, and which page.
    source: str
    page_link: str
    description: str
    footprint: str
    pins: Tuple[Pin, ...]
    notes: Tuple[str, ...]
    symbol: str
    #: Free calls without an account left today; None when there is a key.
    left: Optional[int] = None


@dataclass(frozen=True)
class Suggested:
    """KiCad's own symbol for a part that SheetsData makes none for."""

    #: "MCU_ST_STM32F1:STM32F103C8Tx"
    symbol: str
    footprint: str
    #: "agrees", "differs" or "not_compared": its pins and the datasheet's.
    verdict: str
    #: The release that was compared: "KiCad 10.0.9".
    release: str
    #: One value for the pins that were compared.
    pins: str


class Refusal(Exception):
    """No symbol: why, and what to do instead. Never holds the key."""

    def __init__(
        self,
        why: str,
        instead: str = "",
        *,
        settings: bool = False,
        library: Optional[Suggested] = None,
    ) -> None:
        super().__init__(why)
        self.why = why
        self.instead = instead
        #: The key in the settings is what to look at.
        self.settings = settings
        #: KiCad's own symbol, if the service named it.
        self.library = library


def clean_key(text: str) -> str:
    """A key as it is sent, or "" for none. Raises ``Refusal`` for what can't be one:
    Python's own error for a bad header would print it."""
    key = "".join(text.split())
    if key.lower().startswith("bearer"):
        key = key[6:]
    if key and not re.fullmatch(r"[A-Za-z0-9._~+/=\-]{8,512}", key):
        raise Refusal(
            "The key in the settings has characters that no key has.",
            f"Copy it again from {KEYS_PAGE}.",
            settings=True,
        )
    return key


def ask(
    part: str, key: str = "", *, endpoint: str = ENDPOINT, kicad: str = "", timeout: float = TIMEOUT_S
) -> Answer:
    """The symbol of a part. Raises ``Refusal``."""
    part = " ".join(part.split())
    if not part:
        raise Refusal("No part number was given.", "Type the maker's order number.")
    result = _called(part, clean_key(key), _checked_endpoint(endpoint), kicad, timeout)
    if result.get("error") or result.get("error_type"):
        raise Refusal(
            _sentence(result.get("error") or "The service answered with an error.").removeprefix(
                "No symbol: "
            ),
            _advice(result.get("hint")),
            library=_suggested(result.get("kicad_library")),
        )
    if not isinstance(result.get("content"), str) or result.get("format") != "kicad_sym":
        raise _without_symbol(part, result)
    return _answer(part, result, with_key=bool(clean_key(key)))


def pins_of(symbol: str) -> Tuple[Pin, ...]:
    """The pins of a library's one symbol, by number."""
    found: List[Pin] = []

    def look(node: Any) -> None:
        if not isinstance(node, list) or not node:
            return
        if node[0] == "pin" and len(node) > 2:
            named = {f[0]: str(f[1]) for f in node if isinstance(f, list) and len(f) > 1}
            found.append(Pin(named.get("number", ""), named.get("name", ""), str(node[1])))
            return
        for inner in node:
            look(inner)

    look(parse(symbol))
    return tuple(sorted(found, key=lambda pin: _in_order(pin.number)))


def _in_order(number: str) -> Tuple[Any, ...]:
    """1, 2, 10, A1, A2, A10, EP."""
    pieces = re.findall(r"\d+|\D+", number)
    ball = len(pieces) == 2 and pieces[1].isdigit()
    group = 0 if number.isdigit() else 1 if ball else 2
    return group, [(0, int(p), "") if p.isdigit() else (1, len(p), p) for p in pieces]


# ---------------------------------------------------------------------------
# The call
# ---------------------------------------------------------------------------


class _NoRedirects(urllib.request.HTTPRedirectHandler):
    """The key goes to the address it was meant for and to no other."""

    def redirect_request(self, *_args: Any, **_kwargs: Any) -> None:
        return None


def _checked_endpoint(endpoint: str) -> str:
    parts = urlsplit(endpoint)
    if parts.scheme == "https" or (parts.scheme == "http" and parts.hostname in _LOOPBACK):
        return endpoint
    raise Refusal("The service's address must begin with https.")


def _called(part: str, key: str, endpoint: str, kicad: str, timeout: float) -> Dict[str, Any]:
    body = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "tools/call",
        "params": {
            "name": "read_datasheet",
            "arguments": {"part_number": part, "section": "pinout", "format": "kicad_sym"},
        },
    }
    client = f"SheetsData-KiCad/{VERSION}" + (f" KiCad/{kicad}" if kicad else "")
    headers = {
        "Content-Type": "application/json",
        "Accept": "application/json, text/event-stream",
        "User-Agent": client,
    }
    if key:
        headers["Authorization"] = f"Bearer {key}"
    request = urllib.request.Request(endpoint, json.dumps(body).encode(), headers)
    handlers: List[urllib.request.BaseHandler] = [_NoRedirects()]
    if endpoint.startswith("https"):
        handlers.append(urllib.request.HTTPSHandler(context=_trusted()))
    else:
        handlers.append(urllib.request.ProxyHandler({}))
    try:
        with urllib.request.build_opener(*handlers).open(request, timeout=timeout) as response:
            text = response.read(_LARGEST_ANSWER + 1)
    except urllib.error.HTTPError as exc:
        raise _refused_call(exc, bool(key)) from None
    except http.client.HTTPException:
        raise Refusal("The service's answer could not be read.", "Try again in a minute.") from None
    except (urllib.error.URLError, socket.timeout, ssl.SSLError, OSError) as exc:
        raise _no_connection(exc) from None
    if len(text) > _LARGEST_ANSWER:
        raise Refusal("The service's answer was too long to be one symbol.", "Try again.")
    return _result(text.decode("utf-8", "replace"))


def _trusted() -> ssl.SSLContext:
    """The computer's own certificates. KiCad's Python on a Mac knows of none, but
    brings a set along; the system has one too."""
    context = ssl.create_default_context()
    if context.cert_store_stats().get("x509_ca"):
        return context
    try:
        import certifi

        context.load_verify_locations(certifi.where())
    except (ImportError, OSError):
        if sys.platform == "darwin":
            context.load_verify_locations("/etc/ssl/cert.pem")
    return context


def _result(text: str) -> Dict[str, Any]:
    """The tool's answer in a JSON-RPC message, by itself or as an event stream."""
    for piece in re.split(r"\r?\n\r?\n", text) if not text.lstrip().startswith("{") else [text]:
        data = piece
        if not piece.lstrip().startswith("{"):
            lines = [line[5:].strip() for line in piece.splitlines() if line.startswith("data:")]
            data = "\n".join(lines)
        try:
            message = json.loads(data)
        except ValueError:
            continue
        if not isinstance(message, dict) or message.get("id") != 1:
            continue
        if isinstance(message.get("error"), dict):
            raise Refusal(_sentence(message["error"].get("message") or "The service failed."))
        result = message.get("result")
        if isinstance(result, dict):
            return _body(result)
    raise Refusal("The service's answer could not be read.", "Try again in a minute.")


def _body(result: Mapping[str, Any]) -> Dict[str, Any]:
    if isinstance(result.get("structuredContent"), dict):
        return dict(result["structuredContent"])
    for block in result.get("content") or []:
        if isinstance(block, dict) and block.get("type") == "text":
            try:
                body = json.loads(block.get("text") or "")
            except ValueError:
                raise Refusal(_sentence(block.get("text"))) from None
            if isinstance(body, dict):
                return body
    return {}


# ---------------------------------------------------------------------------
# What it means
# ---------------------------------------------------------------------------


def _refused_call(error: urllib.error.HTTPError, with_key: bool) -> Refusal:
    if error.code in (401, 403) and with_key:
        return Refusal(
            "SheetsData did not accept the key in the settings.",
            f"It may have been removed. Look at {KEYS_PAGE}, or empty the field to go on without.",
            settings=True,
        )
    if error.code in (401, 403, 429) and not with_key:
        return Refusal(
            "No more calls without an account right now: there are a few a day.",
            f"Try again tomorrow, or make a free key at {KEYS_PAGE} and put it in the settings.",
            settings=True,
        )
    if error.code == 429:
        return Refusal("Too many calls at once for this key.", "Try again in a minute.")
    if 300 <= error.code < 400:
        return Refusal("The service has moved.", "Look for a newer version of this plugin.")
    return Refusal(f"The service failed (HTTP {error.code}).", "Try again in a minute.")


def _no_connection(error: BaseException) -> Refusal:
    reason = getattr(error, "reason", error)
    if isinstance(reason, socket.timeout) or "timed out" in str(reason):
        return Refusal("The service did not answer in time.", "Try again in a minute.")
    if isinstance(reason, ssl.SSLError):
        return Refusal(
            "The service's certificate could not be checked, so nothing was sent.",
            "A proxy between this computer and the internet can be the cause.",
        )
    return Refusal(
        "SheetsData could not be reached.", "Check the internet connection, then try again."
    )


def _without_symbol(part: str, result: Mapping[str, Any]) -> Refusal:
    if result.get("status") in ("extracting", "queued", "in_progress", "pending", "resolving"):
        seconds = result.get("retry_after")
        wait = f"about {seconds} seconds" if isinstance(seconds, int) else "a few minutes"
        return Refusal(
            f"SheetsData is reading {part}'s datasheet for the first time.",
            f"Look again in {wait}.",
        )
    return Refusal(
        _sentence(result.get("message") or f"There is no symbol for {part}."),
        _advice(result.get("hint")),
    )


def _answer(part: str, result: Mapping[str, Any], *, with_key: bool) -> Answer:
    symbol = str(result["content"])
    try:
        pins = pins_of(symbol)
        fields = _fields(symbol)
    except FormatError as exc:
        raise Refusal(f"The symbol that came back is not whole: {exc}.", "Try again.") from None
    if not pins:
        raise Refusal("The symbol that came back has no pins.", "Try again.")
    number = str(result.get("part_number") or part)
    maker = str(result.get("manufacturer") or "")
    cited = str(result.get("citation") or "")
    notes = [str(note) for note in result.get("notes") or [] if note]
    if (warning := result.get("data_quality_warning")) and isinstance(warning, str):
        notes.insert(0, warning)
    if _letters(number) != _letters(part):
        notes.insert(0, f"You asked for {part}. This is the symbol of {number}.")
    link = str(result.get("citation_url") or "")
    left = re.search(r"(\d+) calls? left today", str(result.get("account_notice") or ""))
    none_left = "today's last call" in str(result.get("account_notice") or "")
    return Answer(
        part=number,
        maker=maker,
        package=str(result.get("package") or ""),
        package_by=str(result.get("package_source") or ""),
        source=fields.get("Pinout source") or ", ".join(filter(None, (maker, cited))),
        page_link=link if link.startswith("https://") else "",
        description=fields.get("ki_description") or fields.get("Description") or "",
        footprint=str(result.get("footprint") or ""),
        pins=pins,
        notes=tuple(notes),
        symbol=symbol,
        left=None if with_key else int(left[1]) if left else 0 if none_left else None,
    )


def _fields(symbol: str) -> Dict[str, str]:
    whole = parse(symbol)
    inner = [n for n in whole if isinstance(n, list) and n and n[0] == "symbol"]
    fields = inner[0] if inner else []
    return {
        str(f[1]): str(f[2])
        for f in fields
        if isinstance(f, list) and len(f) > 2 and f[0] == "property"
    }


def _letters(number: str) -> str:
    return re.sub(r"[^A-Z0-9]", "", number.upper())


#: The service speaks to programs, which are told of its other tools. Someone in
#: KiCad has the datasheet instead.
_FOR_PROGRAMS = (
    (r"[^.]*\banalyze_image\b[^.]*\.", " Take the pins from the drawing in the datasheet."),
    (r"\bUpload the part's own datasheet with request_datasheet_upload\b",
     "Look for the part's own datasheet at its maker"),
    (r"\bRead(?: the pins with)? section='pinout'(?: now)?", "Look at the pins in the datasheet"),
    (r"\bread(?: the pins with)? section='pinout'(?: now)?", "look at the pins in the datasheet"),
)
#: What is left of a tool's name or its argument.
_A_TOOL = re.compile(r"\b[a-z]+(?:_[a-z]+)+\b|\b\w+=['\"]")


def _suggested(said: Any) -> Optional[Suggested]:
    if not isinstance(said, dict):
        return None
    fields = [str(said.get(k) or "") for k in ("symbol", "footprint", "verdict", "library", "pins")]
    whole = fields[0] and fields[4] and fields[2] in ("agrees", "differs", "not_compared")
    return Suggested(*fields) if whole else None


def _advice(text: Any) -> str:
    """What to do instead, for a person: without the names of the service's tools."""
    plain = _sentence(text)
    for pattern, words in _FOR_PROGRAMS:
        plain = re.sub(pattern, words, plain)
    kept = [s for s in re.split(r"(?<=[.!?]) +", plain.strip()) if not _A_TOOL.search(s)]
    return " ".join(kept) or ("Look at the pins in the datasheet." if plain else "")


def _sentence(text: Any) -> str:
    """The service's words on one line, of a length a window can show."""
    plain = " ".join(str(text or "").split())
    return plain if len(plain) <= 900 else plain[:900].rsplit(" ", 1)[0] + " ..."
