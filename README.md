# SheetsData for KiCad

Type a part's order number in KiCad and get its schematic symbol, made from the
pin table in the maker's own datasheet. The window shows the part, its package
and what in the datasheet says so, whose datasheet it is, the page, and every
pin. One button adds the symbol to a library you choose.

A symbol is only given when the datasheet settles every pin of that very
package. When it does not, the window says why, and what to do instead: which
order number to ask for, or which page to look at. A wrong symbol costs a board,
a refusal costs a minute.

## Use it

1. Install the package in KiCad's Plugin and Content Manager (*Install from
   File...*) and say yes when KiCad asks to switch its API on. Then restart
   KiCad once: it prepares new plugins when it starts, which takes a minute.
2. Press the green chip at the right end of the toolbar of the schematic or the
   PCB editor. In a narrow window it is behind the small arrow there.
3. Type the order number, look at the pins, choose a library, press *Add symbol*.

It offers this project's libraries, your own global ones, and a new library
called `SheetsData` for either. KiCad reads its list of libraries when a project
is opened, so after making a new one, close and open the project once.

## Your libraries

- The symbol goes into the library you chose. Nothing else in it changes.
- A symbol that has the same name is never replaced.
- A copy of the file as it was is kept beside it, in `sheetsdata-backups`.
- For a new library one line is added to KiCad's list of libraries, after a copy
  of that too.
- KiCad's own libraries, and those its content manager installed, are not offered.

## What is sent

The part number, the plugin's and KiCad's version, and your key if you gave one,
over HTTPS to `mcp.sheetsdata.com`. Nothing of your project.

A few lookups a day work without an account. A free key from
<https://sheetsdata.com/dashboard/keys> gives more: put it in *Settings*. It is
kept in `plugins/com.sheetsdata.kicad/settings.json` in KiCad's settings folder,
readable by you alone, and is never printed or logged.

## Work on it

It needs nothing that KiCad does not bring along: its Python (3.9 on a Mac) and
its wxPython. On Debian and Ubuntu those are the packages `python3-wxgtk4.0`
and `python3-venv`, which KiCad needs for any plugin of this kind.

    python3 -m unittest discover tests      # the tests, with any Python 3.9+
    python3 tools/build.py                  # the package, in dist/

`SHEETSDATA_KICAD_URL` points it at another server, such as `tests/replay.py`,
which answers with recorded symbols and refusals.

MIT licence.
