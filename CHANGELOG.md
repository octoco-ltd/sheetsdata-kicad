# Changelog

## 0.2.1

- **SheetsData's new logo** on the toolbar button and in the Plugin and Content Manager.
  Nothing else changes.

## 0.2.0

- **KiCad's own symbol, held against the datasheet.** Where the datasheet does not settle
  every pin, the window names the symbol that KiCad has for that very part and says one of
  three things: all its pins agree with the datasheet, on this page; it differs, in these
  pins; or it was not compared in every pin, and why.
- **Your copy of it, not just ours.** The plugin reads that symbol in the library your KiCad
  came with and lists its pins. If they are not the ones that were compared, it warns you
  first. It only reads: KiCad's libraries stay as they are.
- **Copy its name.** When the pins agree, one button copies the symbol's name, to type after
  pressing A in the schematic editor.
- **Install and update from inside KiCad**, by the address
  https://sheetsdata.com/kicad/repository.json.

## 0.1.0

First version. Type a part's order number and add its symbol, made from the pin table in the
maker's own datasheet. When the datasheet does not settle the pins, it says why instead.
