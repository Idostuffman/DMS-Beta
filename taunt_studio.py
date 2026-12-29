"""Deadlock Taunt Studio — Local Web GUI + CLI for creating, importing, building, and sharing Deadlock taunts."""

from __future__ import annotations

import argparse
import base64
import json
import sys
import urllib.parse
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "tools"))
from tools import taunt_studio_pipeline as pipe

UI_HTML = Path(__file__).resolve().parent / "tools" / "studio_ui.html"


class StudioHandler(BaseHTTPRequestHandler):
    def log_message(self, format: str, *args) -> None:  # noqa: A002
        pass

    def _send_json(self, code: int, payload: dict) -> None:
        raw = json.dumps(payload).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def _read_json(self) -> dict:
        length = int(self.headers.get("Content-Length", "0"))
        body = self.rfile.read(length) if length > 0 else b"{}"
        return json.loads(body.decode("utf-8"))

    def do_GET(self) -> None:  # noqa: N802
        parsed = urllib.parse.urlparse(self.path)
        qs = urllib.parse.parse_qs(parsed.query)

        if parsed.path == "/":
            html = UI_HTML.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(html)))
            self.end_headers()
            self.wfile.write(html)
            return

        if parsed.path == "/api/state":
            m = pipe.load_manifest()
            slot = int(m.get("vpk_slot", 50))
            vpk_path = pipe.DIST_DIR / f"pak{slot:02d}_dir.vpk"
            self._send_json(200, {
                "manifest": m,
                "health": pipe.check_paths_health(m),
                "presets": pipe.POSE_PRESETS,
                "dist_vpk_exists": vpk_path.exists(),
                "dist_vpk_path": str(vpk_path),
            })
            return

        if parsed.path == "/api/tf2/classes":
            m = pipe.load_manifest()
            self._send_json(200, {"classes": pipe.list_tf2_classes(m["paths"]["tf2_dir"])})
            return

        if parsed.path == "/api/tf2/anims":
            m = pipe.load_manifest()
            mdl = qs.get("mdl", ["models/player/heavy_animations.mdl"])[0]
            self._send_json(200, {"anims": pipe.list_tf2_anims(m["paths"]["tf2_dir"], mdl)})
            return

        if parsed.path == "/api/tf2/sounds":
            m = pipe.load_manifest()
            q = qs.get("q", [""])[0]
            self._send_json(200, {"sounds": pipe.list_tf2_sounds(m["paths"]["tf2_dir"], q)})
            return

        self._send_json(404, {"error": "Not found"})

    def do_POST(self) -> None:  # noqa: N802
        parsed = urllib.parse.urlparse(self.path)
        try:
            if parsed.path == "/api/manifest":
                data = self._read_json()
                saved = pipe.save_manifest(data)
                self._send_json(200, {"ok": True, "manifest": saved, "health": pipe.check_paths_health(saved)})
                return

            if parsed.path == "/api/auto-detect":
                m = pipe.load_manifest()
                m["paths"] = pipe.auto_detect_paths()
                pipe.save_manifest(m)
                self._send_json(200, {"ok": True, "manifest": m, "health": pipe.check_paths_health(m)})
                return

            if parsed.path == "/api/upload":
                data = self._read_json()
                fname = Path(data["filename"]).name
                raw = base64.b64decode(data["data_b64"])
                pipe.IMPORTS_DIR.mkdir(parents=True, exist_ok=True)
                dest = pipe.IMPORTS_DIR / fname
                dest.write_bytes(raw)
                self._send_json(200, {"ok": True, "rel_path": f"imports/{fname}"})
                return

            if parsed.path in ("/api/build", "/api/install", "/api/export-zip"):
                logs: list[str] = []
                m = pipe.load_manifest()
                if parsed.path == "/api/build":
                    out = pipe.build_mod_from_manifest(m, log_cb=logs.append)
                elif parsed.path == "/api/install":
                    out = pipe.install_to_deadlock(m, log_cb=logs.append)
                else:
                    out = pipe.export_share_zip(m, log_cb=logs.append)
                self._send_json(200, {"ok": True, "log": "\n".join(logs), "output_path": str(out)})
                return

            self._send_json(404, {"error": "Not found"})
        except Exception as exc:
            self._send_json(500, {"ok": False, "error": str(exc)})


def main() -> None:
    parser = argparse.ArgumentParser(description="Deadlock Taunt Studio")
    parser.add_argument(
        "command", nargs="?", default="app",
        choices=["app", "web", "serve", "build", "install", "export-zip"],
    )
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args()

    if args.command == "app":
        from DeadlockTauntStudio import launch_desktop_app
        raise SystemExit(launch_desktop_app())
    if args.command == "build":
        pipe.build_mod_from_manifest()
        return
    if args.command == "install":
        pipe.install_to_deadlock()
        return
    if args.command == "export-zip":
        pipe.export_share_zip()
        return

    server = ThreadingHTTPServer(("127.0.0.1", args.port), StudioHandler)
    url = f"http://127.0.0.1:{args.port}/"
    print(f"Deadlock Taunt Studio running at {url} (Press Ctrl+C to stop)")
    if not args.no_browser:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down Deadlock Taunt Studio.")
        server.server_close()


if __name__ == "__main__":
    main()
