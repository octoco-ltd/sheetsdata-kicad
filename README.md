# SheetsData for KiCad

Type a part's order number in KiCad and get its schematic symbol, made from the
pin table in the maker's own datasheet. The window shows the part, its package
and what in the datasheet says so, whose datasheet it is, the page, and every
pin. One button adds the symbol to a library you choose.

A symbol is only given when the datasheet settles every pin of that very
package. When it does not, the window says why, and what to do instead: which
order number to ask for, or which page to look at. A wrong symbol costs a board,
a refusal costs a minute.

Where there is none, the window may name KiCad's own symbol for that very part, and
say whether its pins agree with the datasheet. It then reads the symbol in the library
your KiCad came with: if its pins are not the ones that were compared, it warns you and
shows them. It copies the symbol's name for you to place it; KiCad's libraries stay as
they are.

## Install it

In KiCad 10, or KiCad 9.0.1 or later:

1. Open the *Plugin and Content Manager*, press *Manage...*, then the plus, and
   paste this address:

       https://sheetsdata.com/kicad/repository.json

   Press *OK* and *Save*. That window is small, so the new line can be out of
   sight below the first one.
2. Choose *SheetsData* in the list at the top, press *Install*, then *Apply
   Pending Changes*. Say yes when KiCad asks to enable its API.
3. Restart KiCad once: it prepares new plugins when it starts, which takes a
   minute.

KiCad then finds new versions by itself and offers them in the same window.

Without the address: download the zip of the
[latest release](https://github.com/octoco-ltd/sheetsdata-kicad/releases/latest)
and choose *Install from File...* in that window. KiCad can't tell you about new
versions then.

## Use it

1. Press the SheetsData button, a black S on green, at the right end of the
   toolbar of the schematic or the PCB editor. In a narrow window it is behind
   the small arrow there.
2. Type the order number, look at the pins, choose a library, press *Add symbol*.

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

A new version is released by hand: raise the version in `metadata.json` and
`plugins/sheetsdata_kicad/__init__.py`, build, make the GitHub release `vX.Y.Z`
with the zip from `dist/`, then

    python3 tools/repository.py FOLDER dist/com.sheetsdata.kicad-X.Y.Z.zip

FOLDER holds the files that <https://sheetsdata.com/kicad/repository.json> and
its neighbours are served from. The script fetches the released zip and stops
unless it is the very same file.

MIT licence.
