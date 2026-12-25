"""Adding a symbol leaves everything else on the user's disk as it was."""

import os
import stat
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "plugins"))

from sheetsdata_kicad import libraries, sexpr
from sheetsdata_kicad.libraries import LibraryError, add_symbol, find_places

SYMBOL = """(kicad_symbol_lib (version 20220914) (generator sheetsdata)
  (symbol "TPS54302DDCR_TSOT-23-6" (in_bom yes) (on_board yes)
    (property "Value" "a \\"quoted\\" (value)" (at 0 0 0))
    (symbol "TPS54302DDCR_TSOT-23-6_1_1"
      (pin input line (at 0 0 0) (length 2.54) (name "EN") (number "5")))
  )
)
"""
MINE = """(kicad_symbol_lib
\t(version 20251024)
\t(generator "kicad_symbol_editor")
\t(generator_version "10.0")
\t(symbol "MY (PART)"
\t\t(property "Value" "\u00b5, \\\\ and \\")\\"" (at 0 0 0))
\t)
)
"""


class Disk(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(os.path.realpath(folder.name))
        self.project = self.root / "work" / "board one"
        self.settings = self.root / "config" / "10.0"
        self.kicads = self.root / "app" / "symbols"
        self.addons = self.root / "docs" / "10.0" / "3rdparty"
        for made in (self.project, self.settings, self.kicads, self.addons / "symbols"):
            made.mkdir(parents=True)
        self.env = {
            "KIPRJMOD": str(self.project),
            "KICAD_CONFIG_HOME": str(self.root / "config"),
            "KICAD10_SYMBOL_DIR": str(self.kicads),
            "KICAD10_3RD_PARTY": str(self.addons),
        }
        self.table(self.settings)

    def table(self, folder, *rows):
        lines = "".join(
            f'\t(lib (name "{n}") (type "{t}") (uri "{u}") (options "") (descr ""){more})\n'
            for n, t, u, more in rows
        )
        text = f"(sym_lib_table\n\t(version 7)\n{lines})\n"
        (folder / "sym-lib-table").write_text(text, encoding="utf-8")
        return text

    def places(self):
        return find_places(self.env, self.addons / "plugins" / "com_sheetsdata_kicad")

    def library(self, text=MINE, name="mine"):
        path = self.project / f"{name}.kicad_sym"
        path.write_bytes(text.encode())
        self.table(self.project, (name, "KiCad", "${KIPRJMOD}/%s.kicad_sym" % name, ""))
        return next(x for x in self.places().libraries if x.name == name)


class Finding(Disk):
    def test_the_users_own_libraries_are_offered_and_kicads_are_not(self):
        for path in (self.project / "a", self.root / "b", self.kicads / "Device",
                     self.addons / "symbols" / "pcm", self.root / "hidden", self.root / "locked"):
            Path(f"{path}.kicad_sym").write_text(MINE, encoding="utf-8")
        os.chmod(self.root / "locked.kicad_sym", 0o444)
        self.table(self.project, ("a", "KiCad", "${KIPRJMOD}/a.kicad_sym", ""),
                   ("gone", "KiCad", "${KIPRJMOD}/gone.kicad_sym", ""),
                   ("odd", "KiCad", "${NOT_SET}/x.kicad_sym", ""),
                   ("old", "Legacy", "${KIPRJMOD}/old.lib", ""))
        nested = self.root / "nested"
        nested.write_text(
            '(sym_lib_table (lib (name "Device") (type "KiCad")'
            ' (uri "${KICAD10_SYMBOL_DIR}/Device.kicad_sym")))', encoding="utf-8")
        self.table(self.settings, ("b", "KiCad", str(self.root / "b.kicad_sym"), ""),
                   ("KiCad", "Table", str(nested), ""),
                   ("pcm", "KiCad", "${KICAD10_3RD_PARTY}/symbols/pcm.kicad_sym", ""),
                   ("off", "KiCad", str(self.root / "hidden.kicad_sym"), " (disabled)"),
                   ("ro", "KiCad", str(self.root / "locked.kicad_sym"), ""))
        found = [(x.scope, x.name, x.new) for x in self.places().libraries]
        self.assertEqual(found, [
            ("project", "SheetsData", True), ("project", "a", False),
            ("global", "SheetsData", True), ("global", "b", False)])

    def test_a_table_that_holds_itself_ends(self):
        self.table(self.settings, ("me", "Table", str(self.settings / "sym-lib-table"), ""))
        self.assertEqual([x.scope for x in self.places().libraries], ["project", "global"])

    def test_without_a_project_only_the_global_ones(self):
        del self.env["KIPRJMOD"]
        self.assertEqual({x.scope for x in self.places().libraries}, {"global"})

    def test_the_settings_are_those_of_the_kicad_it_runs_in(self):
        (self.root / "config" / "9.0").mkdir()
        plugin = self.root / "docs" / "9.0" / "3rdparty" / "plugins" / "x"
        self.assertEqual(find_places(self.env, plugin).settings.name, "9.0")
        self.assertEqual(find_places(self.env, self.root / "elsewhere").settings.name, "10.0")


class Adding(Disk):
    def test_to_a_library_every_other_byte_stays(self):
        library = self.library()
        table = (self.project / "sym-lib-table").read_bytes()
        os.chmod(library.path, 0o640)
        added = add_symbol(library, SYMBOL)
        after = library.path.read_bytes().decode()
        symbol, _name = libraries.the_symbol(SYMBOL)
        self.assertEqual(after, MINE[: MINE.rindex(")")] + "  " + symbol + "\n)\n")
        self.assertEqual([c.read_text(encoding="utf-8") for c in added.backups], [MINE])
        self.assertEqual((self.project / "sym-lib-table").read_bytes(), table)
        self.assertEqual(stat.S_IMODE(library.path.stat().st_mode), 0o640)
        names = [i.name for i in sexpr.children(after)[1] if i.kind == "symbol"]
        self.assertEqual(names, ["MY (PART)", "TPS54302DDCR_TSOT-23-6"])
        self.assertEqual(sorted(p.name for p in self.project.iterdir()),
                         ["mine.kicad_sym", "sheetsdata-backups", "sym-lib-table"])

    def test_the_line_ends_stay(self):
        library = self.library(MINE.replace("\n", "\r\n"))
        add_symbol(library, SYMBOL)
        after = library.path.read_bytes()
        self.assertEqual(after.count(b"\n"), after.count(b"\r\n"))

    def test_a_symbol_of_that_name_is_never_replaced(self):
        library = self.library()
        add_symbol(library, SYMBOL)
        before = library.path.read_bytes()
        with self.assertRaisesRegex(LibraryError, "already has"):
            add_symbol(library, SYMBOL)
        self.assertEqual(library.path.read_bytes(), before)
        self.assertEqual(len(list((self.project / "sheetsdata-backups").iterdir())), 1)

    def test_a_new_project_library_gets_a_line_in_the_projects_table(self):
        table = self.table(self.project, ("x", "KiCad", "${KIPRJMOD}/x.kicad_sym", ""))
        new = self.places().libraries[0]
        self.assertTrue(new.new)
        added = add_symbol(new, SYMBOL)
        self.assertEqual((self.project / "SheetsData.kicad_sym").read_text(encoding="utf-8"), SYMBOL)
        after = (self.project / "sym-lib-table").read_text(encoding="utf-8")
        self.assertTrue(after.startswith(table[: table.rindex(")")]))
        self.assertIn('(name "SheetsData") (type "KiCad") (uri "${KIPRJMOD}/SheetsData.kicad_sym")',
                      after)
        self.assertEqual([c.read_text(encoding="utf-8") for c in added.backups], [table])
        self.assertEqual([(x.name, x.new) for x in self.places().libraries if x.scope == "project"],
                         [("SheetsData", False)])

    def test_a_project_without_a_table_gets_one(self):
        add_symbol(self.places().libraries[0], SYMBOL)
        self.assertEqual([x.name for x in self.places().libraries if x.scope == "project"],
                         ["SheetsData"])

    def test_a_new_global_library_is_made_among_the_users_own(self):
        new = next(x for x in self.places().libraries if x.scope == "global")
        self.assertEqual(new.path, self.addons.parent / "symbols" / "SheetsData.kicad_sym")
        add_symbol(new, SYMBOL)
        self.assertIn(("SheetsData", False),
                      [(x.name, x.new) for x in self.places().libraries if x.scope == "global"])

    def test_a_file_that_is_there_and_in_no_table_is_added_to(self):
        (self.project / "SheetsData.kicad_sym").write_text(MINE, encoding="utf-8")
        added = add_symbol(self.places().libraries[0], SYMBOL)
        self.assertIn("MY (PART)", (self.project / "SheetsData.kicad_sym").read_text("utf-8"))
        self.assertEqual(len(added.backups), 1)

    def test_what_is_not_whole_is_left_alone(self):
        for text, said in ((MINE[:-3], "could not be read"), ("(footprint x)", "not a symbol"),
                           (MINE.replace("20251024", "20200126"), "older format"),
                           ('(kicad_symbol_lib (version 20251024) "', "could not be read")):
            with self.subTest(said=said):
                library = self.library(text)
                with self.assertRaisesRegex(LibraryError, said):
                    add_symbol(library, SYMBOL)
                self.assertEqual(library.path.read_text(encoding="utf-8"), text)

    def test_an_answer_that_is_not_one_symbol_is_not_added(self):
        library = self.library()
        two = SYMBOL.rstrip()[:-1] + '(symbol "SECOND"))'
        for answer in ("", "()", "(kicad_symbol_lib)", SYMBOL[:-4], SYMBOL + "(x)", two):
            with self.subTest(answer=answer[:30]), self.assertRaises(LibraryError):
                add_symbol(library, answer)
        self.assertEqual(library.path.read_text(encoding="utf-8"), MINE)

    def test_a_library_that_changes_meanwhile_is_left_alone(self):
        library = self.library()
        real = libraries._backup

        def saved_by_kicad(path, stamp):
            copy = real(path, stamp)
            path.write_text(MINE.replace("MY", "OUR"), encoding="utf-8")
            return copy

        with mock.patch.object(libraries, "_backup", saved_by_kicad):
            with self.assertRaisesRegex(LibraryError, "meanwhile"):
                add_symbol(library, SYMBOL)
        self.assertIn("OUR (PART)", library.path.read_text(encoding="utf-8"))
        self.assertEqual([p.name for p in self.project.iterdir() if p.name.startswith(".")], [])

    @unittest.skipIf(os.name == "nt", "links need rights on Windows")
    def test_a_link_stays_a_link(self):
        library = self.library()
        real = self.root / "real.kicad_sym"
        os.replace(library.path, real)
        library.path.symlink_to(real)
        add_symbol(library, SYMBOL)
        self.assertTrue(library.path.is_symlink())
        self.assertIn("TPS54302DDCR", real.read_text(encoding="utf-8"))

    def test_each_copy_gets_its_own_name(self):
        library = self.library()
        add_symbol(library, SYMBOL, now=0)
        add_symbol(library, SYMBOL.replace("TPS54302DDCR", "OTHER"), now=0)
        self.assertEqual(len(list((self.project / "sheetsdata-backups").iterdir())), 2)


if __name__ == "__main__":
    unittest.main()
