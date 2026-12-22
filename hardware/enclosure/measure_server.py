"""Local server for the enclosure pages: serves this folder and saves the measurement form.

    python3 measure_server.py            # then open http://localhost:8765/measure.html

GET  serves the files here (viewer.html, parts_spec.html, measure.html, out/...).
POST /save writes the form's answers to measurements.json, which parts.py reads.
"""

import datetime
import functools
import http.server
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PORT = int(sys.argv[1]) if len(sys.argv) > 1 else 8765


class Handler(http.server.SimpleHTTPRequestHandler):
    def do_POST(self):
        if self.path != "/save":
            self.send_error(404)
            return
        try:
            data = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))))
            values = {k: float(v) for k, v in data.get("values", {}).items()}
            notes = {k: str(v)[:2000] for k, v in data.get("notes", {}).items()}
        except (ValueError, TypeError, AttributeError):
            self.send_error(400, "bad measurements")
            return
        out = {"saved": datetime.datetime.now().isoformat(timespec="seconds"),
               "values": values, "notes": notes}
        with open(os.path.join(HERE, "measurements.json"), "w") as f:
            json.dump(out, f, indent=1)
        body = json.dumps({"ok": True, "count": len(values)}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        # No measurements saved yet: answer with an empty set instead of a 404
        if self.path.split("?")[0] == "/measurements.json" and not os.path.exists(
                os.path.join(HERE, "measurements.json")):
            body = b'{"values": {}, "notes": {}}'
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        super().do_GET()

    def end_headers(self):
        self.send_header("Cache-Control", "no-store")  # always show the latest build
        super().end_headers()


if __name__ == "__main__":
    handler = functools.partial(Handler, directory=HERE)
    with http.server.ThreadingHTTPServer(("127.0.0.1", PORT), handler) as srv:
        print(f"http://localhost:{PORT}/measure.html")
        srv.serve_forever()
