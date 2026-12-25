"""Loopback HTTP/1.1 service for MLB 15: The Show (BCUS00236).

Inspired by ChronoRixun's show20-pc/server/server.py, adapted to MLB 15 PS3's
native HTTP/XML REST protocol (zero external Python dependencies required).

Example:
    python -B server/server.py --port 10215 --profile player
"""

import argparse
import datetime
import json
import mimetypes
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from dd import DEFAULT_STUBS, DEFAULT_TICKETS, LocalProfile
from rosters import RosterStore
from routes import KNOWN_ROUTES, Router
from xml_proto import ServiceRegistry, parse_request_data

ROOT = Path(__file__).resolve().parent
DEFAULT_PORT = 10215
DEFAULT_PROFILES_DIR = ROOT / "profiles"


class ServerState:
    def __init__(self, *, profile, rosters, registry, router, verbose=False, log_fp=None):
        self.profile = profile
        self.rosters = rosters
        self.registry = registry
        self.router = router
        self.verbose = verbose
        self.log_fp = log_fp
        self.lock = threading.Lock()
        self.request_count = 0
        self.unhandled_routes = []

    def log(self, message):
        ts = datetime.datetime.now().strftime("%H:%M:%S")
        line = f"[{ts}] {message}"
        with self.lock:
            print(line, flush=True)
            if self.log_fp is not None:
                self.log_fp.write(line + "\n")
                self.log_fp.flush()


def make_handler(state):
    class MLB15Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, format, *args):
            # All request logging goes through state.log()
            return

        def _send_bytes(self, status, content_type, body, extra_headers=None):
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Connection", "close")
            if extra_headers:
                for k, v in extra_headers.items():
                    self.send_header(k, v)
            self.end_headers()
            if body:
                self.wfile.write(body)

        def _handle_request(self):
            content_len = 0
            raw_cl = self.headers.get("Content-Length")
            if raw_cl:
                try:
                    content_len = max(0, int(raw_cl))
                except ValueError:
                    content_len = 0
            # Guard against absurd body sizes on loopback
            if content_len > 64 * 1024 * 1024:
                self._send_bytes(413, "text/plain", b"Payload too large")
                return
            body = self.rfile.read(content_len) if content_len > 0 else b""
            clean_path, params, files = parse_request_data(
                self.path, self.headers.get("Content-Type", ""), body
            )

            # Health endpoint for launcher scripts and tests
            if clean_path == "/health":
                payload = json.dumps({
                    "ok": True,
                    "title": "BCUS00236",
                    "profile": state.profile.username,
                    "has_team": state.profile.has_team(),
                    "stubs": state.profile.stubs,
                    "requests": state.request_count,
                    "services_xml_loaded": state.registry.loaded_count,
                    "roster_files": sorted(state.rosters.files.keys()),
                }).encode("utf-8")
                self._send_bytes(200, "application/json;charset=utf-8", payload)
                return

            # Static local content/roster serving
            if clean_path.startswith("/content/"):
                rel = clean_path[len("/content/"):]
                info = state.rosters.get_file(rel)
                if info is None:
                    self._send_bytes(404, "text/plain", b"Not found")
                    return
                ctype = mimetypes.guess_type(info["name"])[0] or "application/octet-stream"
                data = info["path"].read_bytes()
                state.log(f"CONTENT {info['name']} ({len(data)} bytes)")
                self._send_bytes(200, ctype, data)
                return

            route = state.registry.resolve(clean_path)

            # WWS JSON telemetry endpoint (/games/<uuid>/telemetry)
            if route == "wws.telemetry":
                with state.lock:
                    state.request_count += 1
                state.log(f"{self.command} {clean_path} -> wws.telemetry (200 OK JSON)")
                self._send_bytes(200, "application/json;charset=utf-8", b'{"status":"ok"}')
                return

            with state.lock:
                state.request_count += 1
                xml_body, handled = state.router.dispatch(route, params, files)
                if not handled:
                    tag = f"{self.command} {clean_path} -> {route}"
                    if tag not in state.unhandled_routes:
                        state.unhandled_routes.append(tag)

            if handled:
                if state.verbose:
                    state.log(
                        f"{self.command} {clean_path} [{route}] "
                        f"params={sorted(params.keys())} files={sorted(files.keys())} -> {len(xml_body)}B"
                    )
                else:
                    state.log(f"{self.command} {clean_path} -> {route} ({len(xml_body)}B)")
            else:
                state.log(
                    f"[UNHANDLED] {self.command} {clean_path} (resolved={route}) "
                    f"params={sorted(params.keys())} files={sorted(files.keys())} -> empty OK"
                )

            extra = {
                "Set-Cookie": f"_mlb15_session={state.router.session_uuid}; Path=/",
            }
            self._send_bytes(200, "application/xml;charset=utf-8", xml_body, extra_headers=extra)

        def do_GET(self):
            self._handle_request()

        def do_POST(self):
            self._handle_request()

        def do_PUT(self):
            self._handle_request()

        def do_DELETE(self):
            self._handle_request()

    return MLB15Handler


def create_server(
    *,
    host="127.0.0.1",
    port=DEFAULT_PORT,
    profile_dir=DEFAULT_PROFILES_DIR,
    profile_name="player",
    online_id="PS3Player",
    stubs=DEFAULT_STUBS,
    tickets=DEFAULT_TICKETS,
    services_xml=None,
    roster_source=None,
    verbose=False,
    log_fp=None,
):
    profile = LocalProfile.from_name(
        profile_dir, profile_name, online_id=online_id, stubs=stubs, tickets=tickets
    )
    rosters = RosterStore(roster_source)
    registry = ServiceRegistry(known_routes=KNOWN_ROUTES, services_xml=services_xml)
    # Create server first so port=0 resolves to the actual bound ephemeral port
    httpd = ThreadingHTTPServer((host, port), BaseHTTPRequestHandler)
    actual_port = httpd.server_address[1]
    router = Router(profile, rosters, actual_port)
    state = ServerState(
        profile=profile, rosters=rosters, registry=registry,
        router=router, verbose=verbose, log_fp=log_fp,
    )
    router.log = state.log
    httpd.RequestHandlerClass = make_handler(state)
    return httpd, state


def main(argv=None):
    parser = argparse.ArgumentParser(description="Local loopback server for MLB 15: The Show (BCUS00236)")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT, help="TCP port on 127.0.0.1 (default: 10215)")
    parser.add_argument("--profile", default="player", help="Profile save name under server/profiles/ (default: player)")
    parser.add_argument("--profile-dir", default=str(DEFAULT_PROFILES_DIR), help="Directory for profile JSON files")
    parser.add_argument("--online-id", default="PS3Player", help="Local PSN online ID (default: PS3Player)")
    parser.add_argument("--stubs", type=int, default=DEFAULT_STUBS, help="Starting Stubs for new profiles")
    parser.add_argument("--tickets", type=int, default=DEFAULT_TICKETS, help="Starting Tickets for new profiles")
    parser.add_argument("--services-xml", default=None, help="Optional path to extracted frontend/services.xml")
    parser.add_argument("--roster-source", default=None, help="Optional folder with local roster/content files")
    parser.add_argument("--log-file", default=None, help="Optional log file path")
    parser.add_argument("--verbose", action="store_true", help="Log request parameter names and file keys")
    args = parser.parse_args(argv)

    log_fp = None
    if args.log_file:
        log_path = Path(args.log_file)
        log_path.parent.mkdir(parents=True, exist_ok=True)
        log_fp = log_path.open("a", encoding="utf-8")

    try:
        httpd, state = create_server(
            host="127.0.0.1",
            port=args.port,
            profile_dir=args.profile_dir,
            profile_name=args.profile,
            online_id=args.online_id,
            stubs=args.stubs,
            tickets=args.tickets,
            services_xml=args.services_xml,
            roster_source=args.roster_source,
            verbose=args.verbose,
            log_fp=log_fp,
        )
        state.log(
            f"[mlb15] Listening on http://127.0.0.1:{httpd.server_address[1]} "
            f"(profile={args.profile}, online_id={args.online_id}, "
            f"services_xml={state.registry.loaded_count}, rosters={len(state.rosters.files)})"
        )
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\n[mlb15] Shutting down.")
    finally:
        if log_fp is not None:
            log_fp.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
