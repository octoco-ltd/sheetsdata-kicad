"""The call to the service: what is sent, what an answer means, and that the key stays out
of everything that is shown or printed."""

import contextlib
import io
import json
import sys
import threading
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "plugins")]

import replay
from sheetsdata_kicad import VERSION, service
from sheetsdata_kicad.service import Refusal, ask, clean_key, pins_of

GIVEN = "TPS54302DDCR"


class Service(unittest.TestCase):
    def setUp(self):
        self.server = self.serve()

    def serve(self):
        server = replay.serve()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        return server

    def ask(self, part, key="", **more):
        return ask(part, key, endpoint=self.server.address, **more)

    def refused(self, part, key="", **more):
        with self.assertRaises(Refusal) as caught:
            self.ask(part, key, **more)
        return caught.exception

    def test_a_symbol_with_whose_datasheet_and_which_page(self):
        answer = self.ask(f" {GIVEN.lower()} ")
        self.assertEqual((answer.part, answer.maker), (GIVEN, "Texas Instruments"))
        self.assertTrue(answer.package.startswith("TSOT-23-6"))
        self.assertIn("ordering table", answer.package_by)
        self.assertIn("datasheet p.3", answer.source)
        self.assertEqual([p.number for p in answer.pins], list("123456"))
        self.assertEqual({p.name for p in answer.pins}, {"GND", "SW", "VIN", "FB", "EN", "BOOT"})
        self.assertEqual(answer.left, replay.FREE_CALLS - 1)

    def test_only_the_part_and_the_versions_are_sent(self):
        self.ask(GIVEN, kicad="10.0")
        headers, body = self.server.asked[0]
        self.assertEqual(body["params"], {"name": "read_datasheet", "arguments": {
            "part_number": GIVEN, "section": "pinout", "format": "kicad_sym"}})
        self.assertEqual(headers["User-Agent"], f"SheetsData-KiCad/{VERSION} KiCad/10.0")
        self.assertNotIn("Authorization", headers)
        self.assertEqual({h.lower() for h in headers} - {"accept-encoding", "content-length",
                                                         "connection", "host"},
                         {"content-type", "accept", "user-agent"})

    def test_a_key_is_sent_and_no_free_call_is_counted(self):
        answer = self.ask(GIVEN, f"  {replay.KEY}\n")
        self.assertEqual(self.server.asked[0][0]["Authorization"], f"Bearer {replay.KEY}")
        self.assertIsNone(answer.left)

    def test_a_refusal_says_why_and_what_to_do_instead(self):
        refusal = self.refused("DRV8833")
        self.assertIn("more than one package", refusal.why)
        self.assertIn("order number", refusal.instead)

    def test_advice_for_programs_is_put_for_a_person(self):
        """CD74HCT237E's refusal, live on 26 December 2026, and others the service gives."""
        cases = {
            "Read section='pinout': it gives the drawing, which analyze_image can read. Check the "
            "pins on it before you draw the symbol.":
                "Take the pins from the drawing in the datasheet. Check the pins on it before you "
                "draw the symbol.",
            "Ask for the part number as the datasheet prints it, or read section='pinout' and "
            "check that it is your part's.":
                "Ask for the part number as the datasheet prints it, or look at the pins in the "
                "datasheet and check that it is your part's.",
            "Upload the part's own datasheet with request_datasheet_upload.":
                "Look for the part's own datasheet at its maker.",
            "Poll check_extraction_status. Then ask again.": "Then ask again.",
            "Call read_datasheet(section='pinout').": "Look at the pins in the datasheet.",
            "Ask again with the order number of the one you use.":
                "Ask again with the order number of the one you use.",
            "": "",
        }
        for said, shown in cases.items():
            self.assertEqual(service._advice(said), shown)

    def test_no_free_calls_left(self):
        self.server.left = 1
        self.assertEqual(self.ask(GIVEN).left, 0)
        refusal = self.refused(GIVEN)
        self.assertIn("without an account", refusal.why)
        self.assertIn(service.KEYS_PAGE, refusal.instead)
        self.assertTrue(refusal.settings)

    def test_a_key_that_is_refused(self):
        refusal = self.refused(GIVEN, "sd_wrong_key_000000")
        self.assertIn("did not accept the key", refusal.why)
        self.assertTrue(refusal.settings)

    def test_a_datasheet_read_for_the_first_time(self):
        self.server.trouble = lambda h: h.said(200, {"jsonrpc": "2.0", "id": 1, "result": {
            "content": [], "structuredContent": {"status": "extracting", "retry_after": 30}}})
        self.assertIn("about 30 seconds", self.refused("NEW123").instead)

    def test_answers_that_are_none(self):
        cases = {
            "": "could not be read", "<html>": "could not be read", '{"id": 1}': "could not be read",
            '{"id": 1, "error": {"message": "Bad request"}}': "Bad request",
            '{"id": 1, "result": {"content": []}}': "no symbol",
            json.dumps({"id": 1, "result": {"structuredContent": {
                "format": "kicad_sym", "content": "(kicad_symbol_lib (symbol"}}}): "not whole",
        }
        for text, said in cases.items():
            with self.subTest(text=text):
                def raw(handler, text=text):
                    handler.send_response(200)
                    handler.send_header("Content-Length", str(len(text)))
                    handler.end_headers()
                    handler.wfile.write(text.encode())
                self.server.trouble = raw
                self.assertIn(said, self.refused(GIVEN).why)

    def test_the_key_goes_nowhere_else(self):
        other = self.serve()
        self.server.trouble = lambda h: h.said(302, {}, Location=other.address)
        self.assertIn("moved", self.refused(GIVEN, replay.KEY).why)
        self.assertEqual(other.asked, [])
        for address in ("http://example.org/mcp", "ftp://127.0.0.1/", "file:///etc/hosts"):
            with self.subTest(address=address), self.assertRaises(Refusal):
                ask(GIVEN, replay.KEY, endpoint=address)

    def test_no_connection_and_no_answer(self):
        self.server.server_close()
        self.assertIn("could not be reached", self.refused(GIVEN).why)
        slow = self.serve()
        slow.trouble = lambda h: threading.Event().wait(1)
        with self.assertRaises(Refusal) as caught:
            ask(GIVEN, endpoint=slow.address, timeout=0.3)
        self.assertIn("in time", caught.exception.why)

    def test_the_key_is_in_no_message(self):
        key, said = "sd_secret_9f8e7d6c5b4a", []
        printed = io.StringIO()
        troubles = [None, *(lambda h, s=s: h.said(s, {"error": key}) for s in (401, 403, 429, 500)),
                    lambda h: h.wfile.write(b"nonsense\r\n")]
        with contextlib.redirect_stdout(printed), contextlib.redirect_stderr(printed):
            for trouble in troubles:
                self.server.trouble = trouble
                refusal = self.refused(GIVEN, key)
                said += [repr(refusal), str(refusal), refusal.why, refusal.instead,
                         repr(refusal.__cause__)]
            for odd in (key + "\nX-Other: 1", key + "\u00e9", "Bearer " + key + '"'):
                try:
                    clean_key(odd)
                except Refusal as refusal:
                    said += [repr(refusal), refusal.instead]
        self.assertNotIn("9f8e7d6c", " ".join(said) + printed.getvalue())
        self.assertNotIn("9f8e7d6c", repr(__import__(
            "sheetsdata_kicad.settings", fromlist=["x"]).Settings(key)))


class Keys(unittest.TestCase):
    def test_what_a_key_may_be(self):
        self.assertEqual(clean_key(""), "")
        self.assertEqual(clean_key(" Bearer sd_abc_12345678 \n"), "sd_abc_12345678")
        for bad in ("short", "sd_abc 1234\u20ac5678", 'sd_abc"12345678'):
            with self.subTest(bad=bad), self.assertRaises(Refusal):
                clean_key(bad)


class Pins(unittest.TestCase):
    def test_balls_and_numbers_in_their_order(self):
        text = "(kicad_symbol_lib (symbol \"X\" (symbol \"X_1_1\"" + "".join(
            f'(pin passive line (name "P") (number "{n}"))' for n in ("AA1", "EP", "B1", "A10", "A2", "10", "9")
        ) + ")))"
        self.assertEqual([p.number for p in pins_of(text)], ["9", "10", "A2", "A10", "B1", "AA1", "EP"])


if __name__ == "__main__":
    unittest.main()
