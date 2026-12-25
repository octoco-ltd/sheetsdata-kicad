"""A stand-in for the service that answers with recorded answers, as it does.

    python tests/replay.py [port]      # then SHEETSDATA_KICAD_URL=http://127.0.0.1:8765/mcp

The answers in tests/answers are what the service's own code gave for these parts, one
file per part. A part that has none is refused.
"""

import json
import re
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ANSWERS = Path(__file__).resolve().parent / "answers"
KEY = "sd_test_0123456789abcdef"
FREE_CALLS = 10


def recorded(part: str) -> dict:
    file = ANSWERS / (re.sub(r"[^A-Z0-9.\-]", "_", part.upper()) + ".json")
    if file.is_file():
        return json.loads(file.read_text(encoding="utf-8"))
    return {
        "error": f"No symbol: we have no datasheet for {part}.",
        "error_type": "symbol_refused",
        "retriable": False,
        "hint": "Check the part number against the maker's.",
    }


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *_args):  # what was asked is in server.asked
        pass

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)))
        self.server.asked.append((dict(self.headers), body))
        if self.server.trouble:
            return self.server.trouble(self)
        sent = self.headers.get("Authorization")
        if sent is not None and sent != f"Bearer {KEY}":
            return self.said(401, {"error": "invalid_token", "error_description":
                                   "The access token is invalid, expired or revoked"})
        if sent is None:
            if self.server.left == 0:
                return self.said(401, {"error": "invalid_token", "error_description":
                                       "Authentication required"})
            self.server.left -= 1
        answer = recorded(body["params"]["arguments"]["part_number"])
        if sent is None and "error" not in answer:
            count = self.server.left
            left = (f": {count} call{'' if count == 1 else 's'} left today" if count
                    else "; that was today's last call")
            answer["account_notice"] = f"You are using SheetsData without an account{left}."
        text = json.dumps(answer)
        message = {"jsonrpc": "2.0", "id": body["id"], "result": {
            "content": [{"type": "text", "text": text}],
            "structuredContent": answer, "isError": "error" in answer}}
        payload = f"event: message\r\ndata: {json.dumps(message)}\r\n\r\n".encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def said(self, status, body, **headers):
        payload = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        for name, value in headers.items():
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(payload)


def serve(port: int = 0) -> ThreadingHTTPServer:
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    server.asked, server.left, server.trouble = [], FREE_CALLS, None
    server.address = f"http://127.0.0.1:{server.server_address[1]}/mcp"
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


if __name__ == "__main__":
    running = serve(int(sys.argv[1]) if len(sys.argv) > 1 else 8765)
    print(running.address, flush=True)
    threading.Event().wait()
