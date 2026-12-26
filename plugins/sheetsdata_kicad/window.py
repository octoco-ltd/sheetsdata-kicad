"""The plugin's one window."""

from __future__ import annotations

import os
import threading
import webbrowser
from typing import Callable, Iterable, Optional

import wx

from . import installed, service, settings
from .libraries import Library, LibraryError, Places, add_symbol

__all__ = ["Window"]

_KINDS = {
    "input": "input",
    "output": "output",
    "bidirectional": "in/out",
    "power_in": "supply",
    "power_out": "supply output",
    "open_collector": "open collector",
    "open_emitter": "open emitter",
    "tri_state": "three-state",
    "no_connect": "not connected",
    "passive": "not settled (passive)",
    "unspecified": "not settled",
}
#: What this KiCad's own copy of a symbol is to the one that was compared.
_OWN_COPY = {
    installed.SAME: "Your KiCad's copy has the very pins that were looked at ({release}).",
    installed.OTHER: (
        "Careful: your KiCad has a symbol {name}, and its pins are not those of {release}, which "
        "SheetsData looked at. They are below: check each of them before you use it."
    ),
    installed.ABSENT: "Your KiCad does not have this symbol. It is in {release}.",
}
_FREE = (
    "Without a key you have a few free lookups a day. Your part number is sent to "
    "sheetsdata.com; nothing of your project is."
)


class Window(wx.Dialog):  # type: ignore[misc]
    def __init__(
        self,
        places: Places,
        kept: settings.Settings,
        *,
        ask: Callable[..., service.Answer] = service.ask,
        kicad: str = "",
    ) -> None:
        super().__init__(
            None,
            title="Symbol from the datasheet",
            style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER,
        )
        self._places = places
        self._settings = kept
        self._ask = ask
        self._kicad = kicad
        self._answer: Optional[service.Answer] = None
        self._asked = 0
        #: KiCad's own symbol on show, for the clipboard.
        self._name = ""
        self._build()
        self._show_nothing(_FREE if not kept.key else "Type the maker's order number.")
        self.SetMinSize(self.FromDIP(wx.Size(560, 520)))
        self.SetSize(self.FromDIP(wx.Size(640, 680)))
        self.CentreOnScreen()
        self.part.SetFocus()

    # -- the window -------------------------------------------------------

    def _build(self) -> None:
        gap = self.FromDIP(8)
        whole = wx.BoxSizer(wx.VERTICAL)

        top = wx.BoxSizer(wx.HORIZONTAL)
        top.Add(wx.StaticText(self, label="Part number"), 0, wx.ALIGN_CENTRE_VERTICAL)
        self.part = wx.TextCtrl(self, style=wx.TE_PROCESS_ENTER)
        self.part.SetHint("TPS54302DDCR")
        self.find = wx.Button(self, label="Find")
        self.settings_button = wx.Button(self, label="Settings...")
        top.Add(self.part, 1, wx.LEFT | wx.RIGHT | wx.ALIGN_CENTRE_VERTICAL, gap)
        top.Add(self.find, 0, wx.RIGHT, gap)
        top.Add(self.settings_button, 0)
        whole.Add(top, 0, wx.EXPAND | wx.ALL, gap)

        self.title = wx.StaticText(self, label="")
        font = self.title.GetFont()
        self.title.SetFont(font.Bold().Scaled(1.15))
        whole.Add(self.title, 0, wx.EXPAND | wx.LEFT | wx.RIGHT, gap)
        self.about = wx.TextCtrl(self, style=wx.TE_MULTILINE | wx.TE_READONLY | wx.BORDER_NONE)
        self.about.SetBackgroundColour(self.GetBackgroundColour())
        self.about.SetMinSize(self.FromDIP(wx.Size(-1, 210)))
        whole.Add(self.about, 2, wx.EXPAND | wx.ALL, gap)

        self.page = wx.Button(self, label="Open the datasheet's page")
        whole.Add(self.page, 0, wx.LEFT | wx.RIGHT | wx.BOTTOM, gap)

        self.pins = wx.ListCtrl(self, style=wx.LC_REPORT | wx.LC_SINGLE_SEL)
        for at, (head, width) in enumerate((("Pin", 60), ("Name", 260), ("Type", 170))):
            self.pins.InsertColumn(at, head, width=self.FromDIP(width))
        whole.Add(self.pins, 3, wx.EXPAND | wx.LEFT | wx.RIGHT, gap)

        bottom = wx.BoxSizer(wx.HORIZONTAL)
        bottom.Add(wx.StaticText(self, label="Add to"), 0, wx.ALIGN_CENTRE_VERTICAL)
        labels = [library.label for library in self._places.libraries]
        self.library = wx.Choice(self, choices=labels)
        self.library.SetSelection(self._last_library())
        self.add = wx.Button(self, label="Add symbol")
        close = wx.Button(self, wx.ID_CANCEL, "Close")
        bottom.Add(self.library, 1, wx.LEFT | wx.RIGHT | wx.ALIGN_CENTRE_VERTICAL, gap)
        bottom.Add(self.add, 0, wx.RIGHT, gap)
        bottom.Add(close, 0)
        whole.Add(bottom, 0, wx.EXPAND | wx.ALL, gap)
        self.SetSizer(whole)

        self.find.Bind(wx.EVT_BUTTON, self._on_find)
        self.part.Bind(wx.EVT_TEXT_ENTER, self._on_find)
        self.settings_button.Bind(wx.EVT_BUTTON, self._on_settings)
        self.page.Bind(wx.EVT_BUTTON, self._on_page)
        self.add.Bind(wx.EVT_BUTTON, self._on_add)
        self.library.Bind(wx.EVT_CHOICE, self._on_library)
        self._on_library()

    def _last_library(self) -> int:
        """The one used last, if this project has it, else the first."""
        for at, library in enumerate(self._places.libraries):
            if str(library.path) == self._settings.last_library:
                return at
        return 0 if self._places.libraries else wx.NOT_FOUND

    def _chosen(self) -> Optional[Library]:
        at = self.library.GetSelection()
        return None if at == wx.NOT_FOUND else self._places.libraries[at]

    def _on_library(self, _event: Optional[wx.CommandEvent] = None) -> None:
        chosen = self._chosen()
        self.library.SetToolTip(str(chosen.path) if chosen else "No library to add to was found.")

    # -- asking -----------------------------------------------------------

    def _on_find(self, _event: Optional[wx.CommandEvent] = None) -> None:
        part = self.part.GetValue().strip()
        if not part or not self.find.IsEnabled():
            return
        self._asked += 1
        self.find.Disable()
        self._show_nothing(f"Looking up {part} and checking its pins against the datasheet...")
        threading.Thread(target=self._look, args=(part, self._asked), daemon=True).start()

    def _look(self, part: str, turn: int) -> None:
        outcome: object
        try:
            outcome = self._ask(part, self._settings.key, kicad=self._kicad)
        except service.Refusal as refusal:
            outcome = refusal
            if refusal.library is not None:
                outcome = (refusal, installed.look_up(refusal.library, os.environ))
        except Exception as exc:  # the window must not stay on "Looking up"
            outcome = service.Refusal(f"Something went wrong here ({type(exc).__name__}).")
        wx.CallAfter(self._found, part, turn, outcome)

    def _found(self, part: str, turn: int, outcome: object) -> None:
        if not self or turn != self._asked:
            return
        self.find.Enable()
        if isinstance(outcome, service.Answer):
            self._show(outcome)
        elif isinstance(outcome, tuple):
            self._show_kicads(part, *outcome)
        elif isinstance(outcome, service.Refusal):
            self._show_nothing(
                "\n\n".join(filter(None, (outcome.why, outcome.instead))), f"No symbol for {part}"
            )

    def _show_kicads(self, part: str, refusal: service.Refusal, own: installed.OwnCopy) -> None:
        """KiCad's own symbol: its pins as this KiCad has them, and whether they are the
        ones that were compared with the datasheet."""
        library = refusal.library
        assert library is not None
        name = library.symbol.partition(":")[2]
        good = library.verdict == "agrees" and own.state == installed.SAME
        copy = _OWN_COPY[own.state].format(name=name, release=library.release)
        # What was said of the symbol does not hold for a copy with other pins.
        said = [copy] if own.state == installed.OTHER else [refusal.instead, copy]
        lines = [refusal.why, *said]
        if good:
            lines.append(f"To place it: press A in the schematic editor and type {name}.")
        title = f"{part}: KiCad's own {name} agrees" if good else f"No symbol for {part}"
        self._show_nothing("\n\n".join(filter(None, lines)), title)
        self._list(own.pins)
        if good:
            self._name = name
            self.add.SetLabel("Copy its name")
            self.add.Enable()
            self.Layout()

    def _show_nothing(self, text: str, title: str = "") -> None:
        self._answer = None
        self._name = ""
        self.add.SetLabel("Add symbol")
        self.title.SetLabel(title)
        self.about.SetValue(text)
        self.pins.DeleteAllItems()
        self.page.Disable()
        self.add.Disable()

    def _show(self, answer: service.Answer) -> None:
        self._answer = answer
        self.title.SetLabel(" ".join(filter(None, (answer.part, answer.maker))))
        package = answer.package or "not stated"
        if answer.package_by:
            package += f", by the {answer.package_by}"
        lines = [
            answer.description,
            f"Package: {package}",
            f"Pins from: {answer.source}",
            f"Footprint: {answer.footprint or 'none filled in, choose it yourself'}",
        ]
        if answer.left is not None:
            calls = "lookup" if answer.left == 1 else "lookups"
            lines.append(f"{answer.left} free {calls} left today without a key.")
        lines += [f"\N{BULLET} {note}" for note in answer.notes]
        self.about.SetValue("\n".join(filter(None, lines)))
        self.about.SetInsertionPoint(0)
        self._name = ""
        self.add.SetLabel("Add symbol")
        self._list(answer.pins)
        self.page.Enable(bool(answer.page_link))
        self.add.Enable(self._chosen() is not None)
        self.Layout()

    def _list(self, pins: Iterable[service.Pin]) -> None:
        self.pins.DeleteAllItems()
        for pin in pins:
            row = self.pins.InsertItem(self.pins.GetItemCount(), pin.number)
            self.pins.SetItem(row, 1, pin.name)
            self.pins.SetItem(row, 2, _KINDS.get(pin.kind, pin.kind))

    def _on_page(self, _event: wx.CommandEvent) -> None:
        if self._answer and self._answer.page_link:
            webbrowser.open(self._answer.page_link)

    # -- adding -----------------------------------------------------------

    def _on_add(self, _event: Optional[wx.CommandEvent] = None) -> None:
        if self._name:
            if wx.TheClipboard.Open():
                wx.TheClipboard.SetData(wx.TextDataObject(self._name))
                wx.TheClipboard.Close()
            return
        chosen = self._chosen()
        if self._answer is None or chosen is None:
            return
        try:
            added = add_symbol(chosen, self._answer.symbol)
        except LibraryError as error:
            self._say(str(error), "Nothing was added", wx.ICON_WARNING)
            return
        lines = [f"{added.symbol} is in the library {chosen.name}:\n{chosen.path}"]
        if chosen.new:
            lines.append(
                "The library is new. KiCad reads its list of libraries when a project is "
                "opened: close and open the project once before you look for it."
            )
        else:
            lines.append("Press A in the schematic editor and type the part number.")
        if added.backups:
            copies = "\n".join(str(copy) for copy in added.backups)
            lines.append(f"A copy of what was there before:\n{copies}")
        self._settings.last_library = str(chosen.path)
        self._keep()
        if chosen.new:
            self._places = Places(
                tuple(
                    Library(o.name, o.path, o.scope, o.table) if o is chosen else o
                    for o in self._places.libraries
                ),
                self._places.project,
                self._places.settings,
            )
            self.library.SetString(self.library.GetSelection(), self._chosen().label)
        self._say("\n\n".join(lines), "Symbol added", wx.ICON_INFORMATION)

    # -- settings ---------------------------------------------------------

    def _on_settings(self, _event: wx.CommandEvent) -> None:
        with KeyDialog(self, self._settings.key) as dialog:
            if dialog.ShowModal() != wx.ID_OK:
                return
            try:
                self._settings.key = service.clean_key(dialog.key.GetValue())
            except service.Refusal as refusal:
                self._say(f"{refusal.why} {refusal.instead}", "Key not saved", wx.ICON_WARNING)
                return
        self._keep()

    def _keep(self) -> None:
        try:
            settings.save(self._places.settings, self._settings)
        except OSError as exc:
            self._say(f"The settings could not be saved ({exc.strerror}).", "Settings", wx.ICON_WARNING)

    def _say(self, text: str, title: str, icon: int) -> None:
        wx.MessageBox(text, title, wx.OK | icon, self)


class KeyDialog(wx.Dialog):  # type: ignore[misc]
    def __init__(self, parent: wx.Window, key: str) -> None:
        super().__init__(parent, title="SheetsData settings")
        gap = self.FromDIP(10)
        whole = wx.BoxSizer(wx.VERTICAL)
        words = wx.StaticText(
            self,
            label=(
                "Your SheetsData key. Leave it empty to go on with the free lookups.\n"
                "It is kept in a file in KiCad's settings folder that only you can read."
            ),
        )
        whole.Add(words, 0, wx.ALL, gap)
        self.key = wx.TextCtrl(self, value=key, style=wx.TE_PASSWORD)
        self.key.SetMinSize(self.FromDIP(wx.Size(420, -1)))
        whole.Add(self.key, 0, wx.EXPAND | wx.LEFT | wx.RIGHT, gap)
        make = wx.Button(self, label="Make a free key...")
        make.Bind(wx.EVT_BUTTON, lambda _event: webbrowser.open(service.KEYS_PAGE))
        whole.Add(make, 0, wx.ALL, gap)
        buttons = self.CreateButtonSizer(wx.OK | wx.CANCEL)
        whole.Add(buttons, 0, wx.EXPAND | wx.ALL, gap)
        self.SetSizerAndFit(whole)
        self.CentreOnParent()
