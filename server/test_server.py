"""Unit and loopback end-to-end tests for MLB 15 local server (BCUS00236)."""

import hashlib
import json
import sys
import tempfile
import threading
import unittest
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

SERVER_DIR = Path(__file__).resolve().parent
if str(SERVER_DIR) not in sys.path:
    sys.path.insert(0, str(SERVER_DIR))

from dd import LocalProfile
from rosters import RosterStore
from routes import KNOWN_ROUTES, Router
from server import create_server
from xml_proto import (
    MLB15_DEFAULT_SERVER_KEY,
    MLB15_MULTIPART_BOUNDARY,
    ServiceRegistry,
    envelope,
    parse_request_data,
)


def parse_xml(raw):
    return ET.fromstring(raw.decode("utf-8"))


class XmlAndMultipartTests(unittest.TestCase):
    def test_envelope_escaping_and_status(self):
        raw = envelope('<arena_team name="A &amp; B"/>', status_id=0, message="OK <test>")
        root = parse_xml(raw)
        self.assertEqual(root.tag, "result")
        self.assertEqual(root.find("./status/id").text, "0")
        self.assertEqual(root.find("./status/message").text, "OK <test>")
        self.assertEqual(root.find("./response/arena_team").attrib["name"], "A & B")

    def test_urlencoded_and_query_parsing(self):
        path, params, files = parse_request_data(
            "/mlb_login/login?platform=PS3&foo=bar",
            "application/x-www-form-urlencoded",
            b"console_id=ABC123&ticket=YWJj",
        )
        self.assertEqual(path, "/mlb_login/login")
        self.assertEqual(params["platform"], "PS3")
        self.assertEqual(params["console_id"], "ABC123")
        self.assertEqual(params["ticket"], "YWJj")
        self.assertEqual(files, {})

    def test_mlb15_multipart_boundary(self):
        b = MLB15_MULTIPART_BOUNDARY.encode("ascii")
        logo = b"\x89PNG\r\n\x1a\nFAKEBIN"
        body = (
            b"--" + b + b"\r\n"
            b'Content-Disposition: form-data; name="name"\r\n\r\n'
            b"Porto Sluggers\r\n"
            b"--" + b + b"\r\n"
            b'Content-Disposition: form-data; name="logo"; filename="logo.bin"\r\n'
            b"Content-Type: application/octet-stream\r\n\r\n"
            + logo + b"\r\n"
            b"--" + b + b"--\r\n"
        )
        _, params, files = parse_request_data(
            "/arena_team/upload_creation",
            f"multipart/form-data; boundary={MLB15_MULTIPART_BOUNDARY}",
            body,
        )
        self.assertEqual(params["name"], "Porto Sluggers")
        self.assertIn("logo", files)
        self.assertEqual(files["logo"]["data"], logo)


class ServiceRegistryTests(unittest.TestCase):
    def test_services_xml_exact_and_template(self):
        with tempfile.TemporaryDirectory() as tmp:
            sx = Path(tmp) / "services.xml"
            sx.write_text(
                '<services>'
                '  <service name="mlb_login.login" uri="/v1/auth/login.xml" method="POST" use_ssl="1"/>'
                '  <service name="arena_team.view_by_team" uri="/v1/teams/:id/view" method="GET" use_ssl="0"/>'
                '</services>',
                encoding="utf-8",
            )
            reg = ServiceRegistry(KNOWN_ROUTES, services_xml=sx)
            self.assertEqual(reg.loaded_count, 2)
            self.assertEqual(reg.resolve("/v1/auth/login.xml"), "mlb_login.login")
            self.assertEqual(reg.resolve("/v1/teams/42/view"), "arena_team.view_by_team")
            # Fallback still works for routes not in services.xml
            self.assertEqual(reg.resolve("/arena_home/panels.xml"), "arena_home.panels")
            self.assertEqual(reg.resolve("/session.ping"), "session.ping")

    def test_rails_pluralized_and_telemetry_routes(self):
        reg = ServiceRegistry(KNOWN_ROUTES)
        self.assertEqual(reg.resolve("/mlb_logins/login.xml"), "mlb_login.login")
        self.assertEqual(reg.resolve("/content_updates/latest.xml"), "content_update.latest")
        self.assertEqual(reg.resolve("/policies/view.xml"), "policy.view")
        self.assertEqual(reg.resolve("/inventories/open_pack.xml"), "inventory.open_pack")
        self.assertEqual(reg.resolve("/arena_teams/create.xml"), "arena_team.create")
        self.assertEqual(reg.resolve("/live_games/ticker.xml"), "live_games.tickers")
        self.assertEqual(
            reg.resolve("/games/bd8605f0-aaee-11e4-8cf5-2c27d7f0f353/telemetry"),
            "wws.telemetry",
        )


class ProfileAndRouteTests(unittest.TestCase):
    def test_login_and_dd_lifecycle_persists(self):
        with tempfile.TemporaryDirectory() as tmp:
            prof = LocalProfile.from_name(tmp, "tester", online_id="ChronoFan", stubs=2500, tickets=50)
            rosters = RosterStore()
            router = Router(prof, rosters, 10215)

            # Login
            raw, ok = router.dispatch("mlb_login.login", {"platform": "PS3", "console_id": "X"}, {})
            self.assertTrue(ok)
            root = parse_xml(raw)
            self.assertEqual(root.find("./status/id").text, "0")
            ld = root.find("./response/login_data")
            self.assertEqual(ld.attrib["player_name"], "ChronoFan")
            fls = root.find("./response/fls_data")
            self.assertEqual(fls.attrib["server_address"], "127.0.0.1")
            self.assertEqual(fls.attrib["server_port"], "10215")
            self.assertEqual(fls.attrib["server_private_key"], MLB15_DEFAULT_SERVER_KEY)
            self.assertTrue(fls.attrib["ticket_session_uuid"])

            # Policy & announcements & post_update & ping
            for r in ("policy.view", "announcement.list", "mlb_login.post_update", "session.ping"):
                out, handled = router.dispatch(r, {}, {})
                self.assertTrue(handled)
                self.assertEqual(parse_xml(out).find("./status/id").text, "0")

            # Create team + logo upload
            raw, ok = router.dispatch(
                "arena_team.create",
                {"name": "Brasilia Aces", "location": "Brasilia", "abbreviation": "BSA", "stadium_id": "2"},
                {"logo": {"filename": "l.bin", "data": b"LOGOBYTES"}},
            )
            self.assertTrue(ok)
            team_node = parse_xml(raw).find("./response/arena_team")
            self.assertEqual(team_node.attrib["name"], "Brasilia Aces")
            self.assertEqual(team_node.attrib["has_team"], "1")
            self.assertEqual(team_node.attrib["logo_version"], "2")

            # Reload from disk and verify persistence
            prof2 = LocalProfile.from_name(tmp, "tester")
            self.assertTrue(prof2.has_team())
            self.assertEqual(prof2.data["team"]["abbreviation"], "BSA")
            self.assertEqual(prof2.data["logos"]["1"]["bytes"], len(b"LOGOBYTES"))

            # Squad view contains all 4 required containers
            router2 = Router(prof2, rosters, 10215)
            sq = parse_xml(router2.dispatch("arena_squad.view_lineup", {}, {})[0]).find("./response/arena_lineups")
            for grp, expected in (("lineup", 9), ("bench", 5), ("starters", 5), ("relief", 7)):
                node = sq.find(f"./{grp}")
                self.assertIsNotNone(node)
                self.assertEqual(len(node.findall("./arena_player")), expected)

            # Open a pack -> inventory grows by 6
            before = len(prof2.data["inventory"])
            pk_raw, _ = router2.dispatch("inventory.open_pack", {"pack_id": "9001"}, {})
            self.assertEqual(len(parse_xml(pk_raw).findall("./response/items/item")), 6)
            self.assertEqual(len(prof2.data["inventory"]), before + 6)

            # CPU game start + finish awards stubs & records win
            start_raw, _ = router2.dispatch("game_player.create_game_and_join_server_cpu", {}, {})
            self.assertEqual(parse_xml(start_raw).find("./response/game").attrib["status"], "started")
            stubs_before = prof2.stubs
            fin_raw, _ = router2.dispatch("game_player.finish", {"win": "1"}, {})
            self.assertEqual(parse_xml(fin_raw).find("./response/game").attrib["wins"], "1")
            self.assertEqual(prof2.stubs, stubs_before + 250)


class LiveLoopbackHttpTests(unittest.TestCase):
    def test_end_to_end_http_and_rosters(self):
        with tempfile.TemporaryDirectory() as tmp:
            roster_dir = Path(tmp) / "rosters"
            roster_dir.mkdir()
            sample = b"ROSTERDATA123"
            (roster_dir / "ROSTER_LIVE.DAT").write_bytes(sample)

            httpd, state = create_server(
                port=0,
                profile_dir=Path(tmp) / "profiles",
                profile_name="live",
                online_id="LoopbackUser",
                roster_source=roster_dir,
            )
            port = httpd.server_address[1]
            t = threading.Thread(target=httpd.serve_forever, daemon=True)
            t.start()
            try:
                base = f"http://127.0.0.1:{port}"

                # Health check
                with urllib.request.urlopen(f"{base}/health", timeout=5) as resp:
                    self.assertEqual(resp.status, 200)
                    health = json.loads(resp.read().decode("utf-8"))
                    self.assertTrue(health["ok"])
                    self.assertEqual(health["profile"], "LoopbackUser")

                # POST mlb_login/login
                data = urllib.parse.urlencode({"platform": "PS3", "console_id": "EMU"}).encode("utf-8")
                req = urllib.request.Request(f"{base}/mlb_login/login", data=data, method="POST")
                with urllib.request.urlopen(req, timeout=5) as resp:
                    self.assertEqual(resp.status, 200)
                    self.assertIn("application/xml", resp.headers.get("Content-Type", ""))
                    self.assertIn("_mlb15_session=", resp.headers.get("Set-Cookie", ""))
                    root = parse_xml(resp.read())
                    self.assertEqual(root.find("./status/id").text, "0")
                    self.assertEqual(root.find("./response/login_data").attrib["player_name"], "LoopbackUser")

                # content_update.latest serves MD5 + downloadable file
                with urllib.request.urlopen(f"{base}/content_updates/latest.xml?content_update_type=LIVE_ROSTERS", timeout=5) as resp:
                    root = parse_xml(resp.read())
                    fnode = root.find("./response/files/file")
                    self.assertIsNotNone(fnode)
                    self.assertEqual(fnode.attrib["md5"], hashlib.md5(sample).hexdigest())
                    file_url = fnode.attrib["url"]
                with urllib.request.urlopen(file_url, timeout=5) as resp:
                    self.assertEqual(resp.read(), sample)

                # WWS JSON telemetry endpoint returns 200 JSON cleanly
                treq = urllib.request.Request(
                    f"{base}/games/bd8605f0-aaee-11e4-8cf5-2c27d7f0f353/telemetry",
                    data=b"{}",
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with urllib.request.urlopen(treq, timeout=5) as resp:
                    self.assertEqual(resp.status, 200)
                    self.assertTrue(json.loads(resp.read().decode("utf-8"))["status"] == "ok")

                # Unknown route returns status=0 empty OK and records in unhandled_routes
                with urllib.request.urlopen(f"{base}/mystery/unknown_action", timeout=5) as resp:
                    root = parse_xml(resp.read())
                    self.assertEqual(root.find("./status/id").text, "0")
                self.assertEqual(len(state.unhandled_routes), 1)
            finally:
                httpd.shutdown()
                httpd.server_close()


if __name__ == "__main__":
    unittest.main()
