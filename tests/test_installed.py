"""KiCad's own symbol on this computer: found, and held against the pins compared."""

import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "plugins"), str(ROOT / "tests")]

import replay  # noqa: E402
from sheetsdata_kicad import installed, service  # noqa: E402

PIN = '(pin {kind} line (at 0 0 0) (length 2.54) (name "{name}" (effects)) (number "{number}" (effects)))'


def _symbol(name, *pins, extends=""):
    above = f'(extends "{extends}")' if extends else ""
    unit = f'(symbol "{name}_1_1" {" ".join(pins)})' if pins else ""
    return f'(symbol "{name}" {above} (property "Reference" "U" (at 0 0 0)) {unit})'


def _pins(second="PD0"):
    return (
        PIN.format(kind="power_in", name="VBAT", number="1"),
        PIN.format(kind="bidirectional", name=second, number="2"),
        PIN.format(kind="output", name="", number="3"),
    )


def _library(*symbols):
    return "(kicad_symbol_lib (version 20251024) " + " ".join(symbols) + ")"


KICADS = "/Applications/KiCad/KiCad.app/Contents/SharedSupport/symbols"


class TheOwnCopy(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.env = {"KICAD10_SYMBOL_DIR": folder.name}
        pins = {"1": service.Pin("1", "VBAT", "power_in"), "2": service.Pin("2", "PD0", "bidirectional"),
                "3": service.Pin("3", "", "output")}
        self.compared = installed._fingerprint(pins)

    def look(self, symbol="MCU:F103Tx", pins=""):
        named = service.Suggested(symbol, "P:LQFP", "agrees", "KiCad 10.0.9", pins or self.compared)
        return installed.look_up(named, self.env)

    def test_the_same_pins_in_one_file_for_all(self):
        (self.folder / "MCU.kicad_sym").write_text(_library(_symbol("Other"), _symbol("F103Tx", *_pins())))
        own = self.look()
        self.assertEqual(own.state, installed.SAME)
        self.assertEqual([(p.number, p.name) for p in own.pins], [("1", "VBAT"), ("2", "PD0"), ("3", "")])

    def test_the_same_pins_in_a_folder_of_files(self):
        folder = self.folder / "MCU.kicad_symdir"
        folder.mkdir()
        (folder / "F103Tx.kicad_sym").write_text(_library(_symbol("F103Tx", *_pins())))
        self.assertEqual(self.look().state, installed.SAME)

    def test_a_symbol_made_from_another_has_its_pins(self):
        made = _library(_symbol("F103Base", *_pins()), _symbol("F103Tx", extends="F103Base"))
        (self.folder / "MCU.kicad_sym").write_text(made)
        self.assertEqual(self.look().state, installed.SAME)

    def test_a_swapped_pin_is_another_symbol(self):
        (self.folder / "MCU.kicad_sym").write_text(_library(_symbol("F103Tx", *_pins("PD1"))))
        own = self.look()
        self.assertEqual(own.state, installed.OTHER)
        self.assertEqual(own.pins[1].name, "PD1")

    def test_a_kicad_without_it(self):
        self.assertEqual(self.look().state, installed.ABSENT)
        (self.folder / "MCU.kicad_sym").write_text(_library(_symbol("Other", *_pins())))
        self.assertEqual(self.look().state, installed.ABSENT)
        (self.folder / "MCU.kicad_sym").write_text("(not a library")
        self.assertEqual(self.look().state, installed.ABSENT)
        self.env.clear()
        self.assertEqual(self.look().state, installed.ABSENT)

    def test_no_name_leads_out_of_kicads_folder(self):
        (self.folder.parent / "x.kicad_sym").write_text(_library(_symbol("F103Tx", *_pins())))
        self.addCleanup((self.folder.parent / "x.kicad_sym").unlink)
        for symbol in ("../x:F103Tx", "x/../../x:F103Tx", "MCU:", ":F103Tx", "MCU:../F103Tx"):
            self.assertEqual(self.look(symbol).state, installed.ABSENT, symbol)


@unittest.skipUnless(os.path.isdir(KICADS), "no KiCad here")
class TheRealKiCad(unittest.TestCase):
    """What the service's code said of these (tests/answers), and the KiCad on this computer."""

    def test_the_symbols_it_names_are_there(self):
        for part, state in (("STM32F103C8T6", installed.SAME), ("TJA1051T_3", installed.SAME)):
            said = replay.recorded(part)["kicad_library"]
            own = installed.look_up(service._suggested(said), {"KICAD10_SYMBOL_DIR": KICADS})
            self.assertEqual(own.state, state, part)


class WhatTheServiceNames(unittest.TestCase):
    def setUp(self):
        self.server = replay.serve()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def refused(self, part):
        with self.assertRaises(service.Refusal) as caught:
            service.ask(part, endpoint=self.server.address)
        return caught.exception

    def test_a_refusal_with_kicads_symbol(self):
        refusal = self.refused("STM32F103C8T6")
        self.assertEqual(refusal.library.symbol, "MCU_ST_STM32F1:STM32F103C8Tx")
        self.assertEqual(refusal.library.verdict, "agrees")
        self.assertIn("agree with the datasheet", refusal.instead)

    def test_one_that_was_not_compared(self):
        refusal = self.refused("TJA1051T/3")
        self.assertEqual(refusal.library.verdict, "not_compared")
        self.assertIn("pin 5", refusal.instead)

    def test_a_refusal_without_one(self):
        self.assertIsNone(self.refused("DRV8833").library)
        self.assertIsNone(service._suggested({"symbol": "A:B", "verdict": "agrees"}))
        self.assertIsNone(service._suggested({"symbol": "A:B", "verdict": "fine", "pins": "x"}))


if __name__ == "__main__":
    unittest.main()
