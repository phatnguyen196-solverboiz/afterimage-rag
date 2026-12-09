"""Loopback-only HTTP server for the demo."""

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from .engine import run_scenario


WEB = Path(__file__).resolve().parent / "web"
ASSETS = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/app.css": ("app.css", "text/css; charset=utf-8"),
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
}


def serve_demo(port: int, fixture: dict, sections: dict, questions: list) -> None:
    class DemoHandler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            request = urlsplit(self.path)
            if request.path in ASSETS:
                name, content_type = ASSETS[request.path]
                self.respond(200, content_type, (WEB / name).read_bytes())
                return
            if request.path == "/api/scenarios":
                self.json(
                    200,
                    [{"id": key, "title": value["title"]} for key, value in fixture["scenarios"].items()],
                )
                return
            if request.path == "/api/replay":
                query = parse_qs(request.query)
                scenario = query.get("scenario", [""])[0]
                if scenario in fixture["scenarios"]:
                    self.json(200, run_scenario(fixture, scenario, sections, questions))
                else:
                    self.json(404, {"error": "Unknown scenario."})
                return
            self.json(404, {"error": "Route not found."})

        def json(self, status: int, payload: dict | list) -> None:
            self.respond(status, "application/json; charset=utf-8", json.dumps(payload).encode("utf-8"))

        def respond(self, status: int, content_type: str, body: bytes) -> None:
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Security-Policy", "default-src 'self'; frame-ancestors 'none'")
            self.end_headers()
            self.wfile.write(body)

    with ThreadingHTTPServer(("127.0.0.1", port), DemoHandler) as server:
        print(f"Afterimage is running at http://127.0.0.1:{server.server_port}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
