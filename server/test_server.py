"""Unit and loopback end-to-end tests for MLB 15 local server (BCUS00236)."""

import hashlib
import io
import json
import socket
import struct
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

SERVER_DIR = Path(__file__).resolve().parent
if str(SERVER_DIR) not in sys.path:
    sys.path.insert(0, str(SERVER_DIR))

from dd import SYNTHETIC_STARTER_IDS, LocalProfile, build_real_starter_squad
from extract_disc_assets import _PureAES128Decryptor, build_live_roster_zip, wad_hash
from fls import AES256ECB, frame_packet
from rosters import RosterStore, load_roster_players
from routes import KNOWN_ROUTES, Router
from server import create_server
from xml_proto import (
    MLB15_DEFAULT_FLS_KEY,
    MLB15_MULTIPART_BOUNDARY,
    ServiceRegistry,
    envelope,
    parse_request_data,
)


REQUIRED_ARENA_PLAYER_ATTRS = (
    "first_name", "last_name", "age", "weight", "height", "skin_tone",
    "position", "role", "service_years", "throw_hand", "bat_hand",
    "secondary_pos_c", "secondary_pos_1b", "secondary_pos_2b", "secondary_pos_3b",
    "secondary_pos_ss", "secondary_pos_lf", "secondary_pos_cf", "secondary_pos_rf",
    "has_actionshot", "i_am_legend", "jersey_number", "original_jersey_number",
    "roster_player_id", "first_name_id", "last_name_id",
    "anim_walkup", "anim_take_pitch_strike", "anim_practice_swing", "anim_stride",
    "anim_take_pitch", "anim_miss", "anim_homerun_left", "anim_homerun_right",
    "is_active", "rwodh_pos", "rwodh_ord",
)

BOOL_ARENA_PLAYER_ATTRS = (
    "secondary_pos_c", "secondary_pos_1b", "secondary_pos_2b", "secondary_pos_3b",
    "secondary_pos_ss", "secondary_pos_lf", "secondary_pos_cf", "secondary_pos_rf",
    "has_actionshot", "i_am_legend", "is_active",
)


def parse_xml(raw):
    return ET.fromstring(raw.decode("utf-8"))


def _assert_valid_arena_players(testcase, ap_node, expected_total=26):
    testcase.assertIsNotNone(ap_node)
    testcase.assertEqual(int(ap_node.attrib["total"]), expected_total)
    players = ap_node.findall("./arena_player")
    testcase.assertEqual(len(players), expected_total)

    active = [p for p in players if p.attrib["is_active"] == "true"]
    testcase.assertEqual(len(active), 25)
    active_hitters = [p for p in active if int(p.attrib["position"]) != 0]
    active_pitchers = [p for p in active if int(p.attrib["position"]) == 0]
    testcase.assertEqual(len(active_hitters), 13)
    testcase.assertEqual(len(active_pitchers), 12)

    starters_pos = []
    starters_ord = []
    pitch_slots = set()
    role_bounds = {1: (0, 4), 2: (0, 0), 3: (0, 1), 4: (0, 3), 5: (0, 2)}

    for p in players:
        for attr in REQUIRED_ARENA_PLAYER_ATTRS:
            testcase.assertIn(attr, p.attrib, f"missing {attr} on player {p.attrib.get('id')}")
        for attr in BOOL_ARENA_PLAYER_ATTRS:
            testcase.assertIn(p.attrib[attr], ("true", "false"))
        pos = int(p.attrib["position"])
        role = int(p.attrib["role"])
        testcase.assertTrue(0 <= pos <= 8)
        testcase.assertTrue(0 <= role <= 5)

        if pos == 0 and p.attrib["is_active"] == "true":
            testcase.assertIn("pitching_role", p.attrib)
            testcase.assertIn("pitching_position", p.attrib)
            pr = int(p.attrib["pitching_role"])
            pp = int(p.attrib["pitching_position"])
            lo, hi = role_bounds[pr]
            testcase.assertTrue(lo <= pp <= hi, f"invalid pitching slot {(pr, pp)}")
            testcase.assertNotIn((pr, pp), pitch_slots)
            pitch_slots.add((pr, pp))
            testcase.assertEqual(p.attrib["rwodh_pos"], "-1")
            testcase.assertEqual(p.attrib["rwodh_ord"], "-1")
        else:
            testcase.assertNotIn("pitching_role", p.attrib)
            testcase.assertNotIn("pitching_position", p.attrib)

        rw_pos = int(p.attrib["rwodh_pos"])
        rw_ord = int(p.attrib["rwodh_ord"])
        if rw_ord >= 0:
            testcase.assertEqual(p.attrib["is_active"], "true")
            testcase.assertNotEqual(pos, 0)
            starters_pos.append(rw_pos)
            starters_ord.append(rw_ord)
        else:
            testcase.assertEqual(rw_pos, -1)

    testcase.assertEqual(sorted(starters_pos), list(range(1, 10)))
    testcase.assertEqual(sorted(starters_ord), list(range(0, 9)))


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
            self.assertEqual(fls.attrib["server_port"], "10216")
            self.assertEqual(fls.attrib["server_private_key"], MLB15_DEFAULT_FLS_KEY)
            self.assertEqual(len(fls.attrib["server_private_key"]), 32)
            self.assertTrue(fls.attrib["ticket_session_uuid"])

            # Policy & announcements & post_update & ping
            for r in ("policy.view", "announcement.list", "mlb_login.post_update", "session.ping"):
                out, handled = router.dispatch(r, {}, {})
                self.assertTrue(handled)
                self.assertEqual(parse_xml(out).find("./status/id").text, "0")

            # arena_team.view before creation returns empty <response/>
            pre_raw, ok = router.dispatch("arena_team.view", {}, {})
            self.assertTrue(ok)
            pre_resp = parse_xml(pre_raw).find("./response")
            self.assertIsNone(pre_resp.find("./arena_team"))
            self.assertIsNone(pre_resp.find("./arena_players"))

            # Create team + logo upload returns BOTH <arena_team> and <arena_players>
            raw, ok = router.dispatch(
                "arena_team.create",
                {"name": "Brasilia Aces", "location": "Brasilia", "abbreviation": "BSA", "stadium_id": "2"},
                {"logo": {"filename": "l.bin", "data": b"LOGOBYTES"}},
            )
            self.assertTrue(ok)
            create_root = parse_xml(raw)
            team_node = create_root.find("./response/arena_team")
            self.assertEqual(team_node.attrib["name"], "Brasilia Aces")
            self.assertEqual(team_node.attrib["has_team"], "1")
            self.assertEqual(team_node.attrib["logo_version"], "2")
            _assert_valid_arena_players(self, create_root.find("./response/arena_players"), expected_total=26)

            # Reload from disk and verify persistence + arena_team.view includes <arena_players>
            prof2 = LocalProfile.from_name(tmp, "tester")
            self.assertTrue(prof2.has_team())
            self.assertEqual(prof2.data["team"]["abbreviation"], "BSA")
            self.assertEqual(prof2.data["logos"]["1"]["bytes"], len(b"LOGOBYTES"))

            router2 = Router(prof2, rosters, 10215)
            view_root = parse_xml(router2.dispatch("arena_team.view", {}, {})[0])
            self.assertEqual(view_root.find("./response/arena_team").attrib["name"], "Brasilia Aces")
            _assert_valid_arena_players(self, view_root.find("./response/arena_players"), expected_total=26)

            # Squad view contains all 4 required containers with <position> entries
            sq = parse_xml(router2.dispatch("arena_squad.view_lineup", {}, {})[0]).find("./response/arena_lineups")
            for grp, expected in (("lineup", 9), ("bench", 5), ("starters", 5), ("relief", 7)):
                node = sq.find(f"./{grp}")
                self.assertIsNotNone(node)
                positions = node.findall("./position")
                self.assertEqual(len(positions), expected)
                for pos_el in positions:
                    for attr in ("pos_value", "roster_player_id", "roster_id", "slot", "all_positions"):
                        self.assertIn(attr, pos_el.attrib)
                    if grp in ("starters", "relief"):
                        self.assertEqual(pos_el.attrib["pos_value"], "0")

            # universal_profile exposes Stubs currency (func_0077A810)
            up_root = parse_xml(router2.dispatch("universal_profile.update_lite", {}, {})[0])
            self.assertEqual(up_root.find("./response/universal_profile").attrib["currency"], "2500")

            # arena_team.view_budget returns <arena_team> (func_002412FC)
            bud_root = parse_xml(router2.dispatch("arena_team.view_budget", {}, {})[0])
            self.assertEqual(bud_root.find("./response/arena_team").attrib["budget"], "2500")

            # inventory.check_for_rewards returns <items count="0"/> (func_001F9100)
            chk_root = parse_xml(router2.dispatch("inventory.check_for_rewards", {}, {})[0])
            self.assertEqual(chk_root.find("./response/items").attrib["count"], "0")

            # The Show Shop (dlc_item.view?filter=PACKS) lists 3 official packs
            shop_root = parse_xml(router2.dispatch("dlc_item.view", {"filter": "PACKS"}, {})[0])
            shop_items = shop_root.findall("./response/items/item")
            self.assertEqual([it.attrib["id"] for it in shop_items], ["10081", "10142", "10143"])
            for it in shop_items:
                for attr in ("cost", "display_cost", "display_value", "sku", "texture_name"):
                    self.assertIn(attr, it.attrib)

            # Buy a Standard Pack (10081) -> deducts 1000 Stubs, grants +1 pack, returns <purchase_id/>
            buy_root = parse_xml(router2.dispatch("dlc_item.buy", {"item_id": "10081"}, {})[0])
            purchase_id = buy_root.find("./response/purchase_id").attrib["id"]
            self.assertGreater(int(purchase_id), 0)
            self.assertEqual(prof2.stubs, 1500)
            pc_raw, pc_ok = router2.dispatch("dlc_item.purchase_complete", {"purchase_id": purchase_id}, {})
            self.assertTrue(pc_ok)
            self.assertEqual(parse_xml(pc_raw).find("./status/id").text, "0")

            # inventory.view_packs returns <items> (NOT <packs>) with type_id="4"
            packs_root = parse_xml(router2.dispatch("inventory.view_packs", {}, {})[0])
            pack_nodes = packs_root.findall("./response/items/item")
            self.assertEqual(len(pack_nodes), 1)
            self.assertEqual(pack_nodes[0].attrib["id"], "10081")
            self.assertEqual(pack_nodes[0].attrib["type_id"], "4")
            self.assertEqual(pack_nodes[0].attrib["quantity"], "6")

            # Open a pack -> consumes 1 pack and adds 6 player cards
            before = len(prof2.data["inventory"])
            pk_raw, _ = router2.dispatch("inventory.open_pack", {"item_id": "10081"}, {})
            self.assertEqual(len(parse_xml(pk_raw).findall("./response/items/item")), 6)
            self.assertEqual(len(prof2.data["inventory"]), before + 6)
            self.assertEqual(prof2.data["packs"][0]["quantity"], 5)

            # arena_squad.view_inventory defaults to SP tab with dynamic_filters & current_tab
            sq_inv_resp = parse_xml(router2.dispatch("arena_squad.view_inventory", {}, {})[0]).find("./response")
            ct = sq_inv_resp.find("./current_tab")
            df = sq_inv_resp.find("./dynamic_filters")
            self.assertIsNotNone(ct)
            self.assertIsNotNone(df)
            self.assertEqual(ct.attrib["current_tab"], "1")
            self.assertEqual(df.attrib["dynamic_pos_filter"], "SP,RP,CP,C,1B,2B,3B,SS,LF,CF,RF")
            self.assertEqual(df.attrib["dynamic_pos_filter_default"], "SP")
            arena_cards = sq_inv_resp.findall("./arena_cards/arena_card")
            self.assertGreaterEqual(len(arena_cards), 5)
            ovrs = [int(c.attrib["ovr"]) for c in arena_cards]
            self.assertEqual(ovrs, sorted(ovrs, reverse=True))
            self.assertIn(arena_cards[0].attrib["in_squad"], ("true", "false"))
            self.assertIn("display_position", arena_cards[0].attrib)
            self.assertIn("rank", arena_cards[0].attrib)
            self.assertEqual(arena_cards[0].attrib["all_positions"], "0")

            # Post-game card picks returns 10 <arena_card>s + <final_result result="9" last="9"/>
            before_picks = len(prof2.data["inventory"])
            picks_root = parse_xml(router2.dispatch("arena_player.create_picks", {"game_id": "g1"}, {})[0])
            self.assertEqual(len(picks_root.findall("./response/arena_cards/arena_card")), 10)
            fr = picks_root.find("./response/final_result")
            self.assertEqual(fr.attrib["result"], "9")
            self.assertEqual(fr.attrib["last"], "9")
            self.assertEqual(len(prof2.data["inventory"]), before_picks + 1)

            # CPU game start + finish awards stubs & records win
            start_raw, _ = router2.dispatch("game_player.create_game_and_join_server_cpu", {}, {})
            self.assertEqual(parse_xml(start_raw).find("./response/game").attrib["status"], "started")
            stubs_before = prof2.stubs
            fin_raw, _ = router2.dispatch("game_player.finish", {"win": "1"}, {})
            self.assertEqual(parse_xml(fin_raw).find("./response/game").attrib["wins"], "1")
            self.assertEqual(prof2.stubs, stubs_before + 250)

    def test_legacy_pack_9001_migrates_to_10081(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "oldpack.json"
            prof = LocalProfile(p, online_id="OldPackUser")
            prof.data["packs"] = [{"id": 9001, "name": "Standard Pack", "type": 1, "quantity": 4, "price": 1000}]
            prof.data.pop("items", None)
            prof.data.pop("next_purchase_id", None)
            prof.save()

            reloaded = LocalProfile(p)
            self.assertEqual(reloaded.data["packs"][0]["id"], 10081)
            self.assertEqual(reloaded.data["packs"][0]["type_id"], 4)
            self.assertEqual(reloaded.data["packs"][0]["quantity"], 4)
            self.assertEqual(reloaded.data["packs"][0]["texture_name"], "15_Standardpack")
            self.assertIn("items", reloaded.data)
            self.assertIn("next_purchase_id", reloaded.data)

    def test_real_starter_squad_and_synthetic_upgrade(self):
        pool = []
        hit_positions = ("C", "C", "1B", "1B", "2B", "2B", "3B", "3B", "SS", "SS", "LF", "LF", "CF", "CF", "RF", "RF", "RF")
        for idx, pos in enumerate(hit_positions):
            rid = 8001 + idx
            oid = 800000 + idx
            ovr = 80 if idx in (2, 12) else 70
            pool.append({
                "id": rid, "item_id": rid, "type_id": 0, "roster_player_id": rid, "online_id": oid,
                "name": f"Hitter {idx}", "first_name": "Hitter", "last_name": f"No{idx}",
                "position": pos, "display_position": pos, "role": "", "is_pitcher": 0,
                "ovr": ovr, "rank": ovr, "rarity_id": 2 if ovr >= 78 else 1,
                "team_id": idx % 30, "mlb_team_id": idx % 30, "original_team_id": idx % 30,
                "actionshot_handle": f"No{idx}_Hitter", "has_actionshot": True, "i_am_legend": False,
                "jersey_number": idx + 10, "bats": "R", "throws": "R",
            })
        pit_roles = ("SP",) * 6 + ("RP",) * 6 + ("CP",)
        for idx, role in enumerate(pit_roles):
            rid = 8101 + idx
            oid = 810000 + idx
            ovr = 81 if idx == 0 else (78 if role == "CP" else 69)
            pool.append({
                "id": rid, "item_id": rid, "type_id": 0, "roster_player_id": rid, "online_id": oid,
                "name": f"Pitcher {idx}", "first_name": "Pitcher", "last_name": f"No{idx}",
                "position": "P", "display_position": role, "role": role, "is_pitcher": 1,
                "ovr": ovr, "rank": ovr, "rarity_id": 2 if ovr >= 78 else 0,
                "team_id": idx % 30, "mlb_team_id": idx % 30, "original_team_id": idx % 30,
                "actionshot_handle": f"No{idx}_Pitcher", "has_actionshot": True, "i_am_legend": False,
                "jersey_number": idx + 40, "bats": "L", "throws": "L",
            })

        # Fresh profile gets 26 real players with valid arena_players XML and lowercase bools
        with tempfile.TemporaryDirectory() as tmp:
            prof = LocalProfile.from_name(tmp, "real_new", online_id="NewUser", roster_players=pool)
            prof.data["team"]["created"] = True
            prof.save()
            for grp, exp in (("lineup", 9), ("bench", 5), ("starters", 5), ("relief", 7)):
                self.assertEqual(len(prof.data["squad"][grp]), exp)
            self.assertTrue(all(8001 <= cid <= 8200 for g in prof.data["squad"].values() for cid in g))
            router = Router(prof, RosterStore(), 10215)
            root = parse_xml(router.dispatch("arena_team.view", {}, {})[0])
            ap = root.find("./response/arena_players")
            _assert_valid_arena_players(self, ap, expected_total=26)
            jnums = [int(p.attrib["jersey_number"]) for p in ap.findall("./arena_player")]
            self.assertTrue(all(10 <= j <= 60 for j in jnums))

            # Verify <arena_card> with filter_pos_name=ALL emits lowercase bool strings, mlb_team_id, all_positions
            sq_inv = parse_xml(router.dispatch("arena_squad.view_inventory", {"filter_pos_name": "ALL"}, {})[0])
            ac = sq_inv.findall("./response/arena_cards/arena_card")
            self.assertEqual(len(ac), 26)
            for card in ac:
                self.assertEqual(card.attrib["has_actionshot"], "true")
                self.assertEqual(card.attrib["i_am_legend"], "false")
                self.assertIn("mlb_team_id", card.attrib)
                self.assertIn("all_positions", card.attrib)
                self.assertLess(int(card.attrib["roster_player_id"]), 65536)

        # Existing synthetic profile upgrades ONLY synthetic starters, preserving team/stubs/packs/pulled card
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "upgrade.json"
            legacy = LocalProfile(p, online_id="UpgradeUser", stubs=3456)
            legacy.data["team"]["created"] = True
            legacy.data["team"]["name"] = "Brazil Holys"
            legacy.data["packs"][0]["quantity"] = 3
            legacy.data["inventory"]["999001"] = {
                "id": 999001, "item_id": 999001, "type_id": 0, "roster_player_id": 999001,
                "name": "Pulled Star", "first_name": "Pulled", "last_name": "Star",
                "position": "CF", "display_position": "CF", "role": "", "is_pitcher": 0,
                "ovr": 96, "rank": 96, "rarity_id": 4, "team_id": 1, "jersey_number": 99,
                "bats": "R", "throws": "R", "quantity": 1,
            }
            legacy.save()

            upgraded = LocalProfile(p, roster_players=pool)
            self.assertEqual(upgraded.data["team"]["name"], "Brazil Holys")
            self.assertEqual(upgraded.stubs, 3456)
            self.assertEqual(upgraded.data["packs"][0]["quantity"], 3)
            self.assertIn("999001", upgraded.data["inventory"])
            for sid in SYNTHETIC_STARTER_IDS:
                self.assertNotIn(str(sid), upgraded.data["inventory"])
            self.assertEqual(len(upgraded.data["inventory"]), 27)  # 26 real starters + 999001
            self.assertTrue(all(8001 <= cid <= 8200 for g in upgraded.data["squad"].values() for cid in g))

            # Existing 32-bit online_id card migrates in-place to 16-bit PLAYER_ID in both inventory & squad
            with tempfile.TemporaryDirectory() as tmp2:
                p2 = Path(tmp2) / "oid_migrate.json"
                oprof = LocalProfile(p2, online_id="OidUser", stubs=2222, roster_players=pool)
                oprof.data["team"]["created"] = True
                oprof.data["team"]["name"] = "Brazil Holys"
                # Replace one starter's key/id with its old 32-bit online_id
                first_rid = oprof.data["squad"]["lineup"][0]
                src_p = next(x for x in pool if x["roster_player_id"] == first_rid)
                old_oid = src_p["online_id"]
                c_obj = oprof.data["inventory"].pop(str(first_rid))
                c_obj["id"] = old_oid
                c_obj["item_id"] = old_oid
                c_obj["roster_player_id"] = old_oid
                oprof.data["inventory"][str(old_oid)] = c_obj
                oprof.data["squad"]["lineup"][0] = old_oid
                oprof.save()

                migrated = LocalProfile(p2, roster_players=pool)
                self.assertEqual(migrated.data["squad"]["lineup"][0], first_rid)
                self.assertIn(str(first_rid), migrated.data["inventory"])
                self.assertNotIn(str(old_oid), migrated.data["inventory"])
                self.assertEqual(migrated.data["inventory"][str(first_rid)]["roster_player_id"], first_rid)

            # Loading a second time does not re-roll an already upgraded squad
            squad_before = dict(upgraded.data["squad"])
            upgraded2 = LocalProfile(p, roster_players=pool)
            self.assertEqual(upgraded2.data["squad"], squad_before)


    def test_legacy_string_positions_serialize_cleanly(self):
        with tempfile.TemporaryDirectory() as tmp:
            prof = LocalProfile.from_name(tmp, "legacy", online_id="LegacyUser")
            # Simulate an older saved player.json with string positions & no age/height/weight/skin_tone
            for card in prof.data["inventory"].values():
                for k in ("age", "weight", "height", "skin_tone", "service_years", "first_name_id", "last_name_id"):
                    card.pop(k, None)
            prof.data["team"]["created"] = True
            prof.data["team"]["name"] = "Legacy Squad"
            prof.save()

            reloaded = LocalProfile.from_name(tmp, "legacy")
            router = Router(reloaded, RosterStore(), 10215)
            raw, ok = router.dispatch("arena_team.view", {}, {})
            self.assertTrue(ok)
            root = parse_xml(raw)
            self.assertEqual(root.find("./response/arena_team").attrib["name"], "Legacy Squad")
            ap = root.find("./response/arena_players")
            _assert_valid_arena_players(self, ap, expected_total=26)
            # Versatile IF / OF bench cards keep valid integer positions
            by_id = {p.attrib["id"]: p for p in ap.findall("./arena_player")}
            self.assertEqual(by_id["1009"].attrib["position"], "2")  # DH -> 1B code
            self.assertEqual(by_id["1009"].attrib["rwodh_pos"], "9")  # DH lineup slot
            self.assertEqual(by_id["1011"].attrib["position"], "3")  # IF -> 2B code
            self.assertEqual(by_id["1013"].attrib["position"], "7")  # OF -> CF code
            self.assertEqual(by_id["2001"].attrib["position"], "0")  # P
            self.assertEqual(by_id["2001"].attrib["pitching_role"], "1")
            self.assertEqual(by_id["2001"].attrib["pitching_position"], "0")

    def test_my_squad_filters_lineup_assign_swap_and_generate(self):
        expected_tabs = ("SP", "RP", "CP", "C", "1B", "2B", "3B", "SS", "LF", "CF", "RF")
        with tempfile.TemporaryDirectory() as tmp:
            prof = LocalProfile.from_name(tmp, "mysquad", online_id="SquadTester")
            # Add a high-OVR CF and a high-OVR SP outside the starter squad
            prof.data["inventory"]["9101"] = {
                "id": 9101, "item_id": 9101, "type_id": 0, "roster_player_id": 9101,
                "name": "Super CF", "first_name": "Super", "last_name": "CF",
                "position": "CF", "display_position": "CF", "role": "", "is_pitcher": 0,
                "ovr": 96, "rank": 96, "rarity_id": 4, "team_id": 1, "mlb_team_id": 1,
                "original_team_id": 1, "bats": "R", "throws": "R", "quantity": 1,
            }
            prof.data["inventory"]["9102"] = {
                "id": 9102, "item_id": 9102, "type_id": 0, "roster_player_id": 9102,
                "name": "Ace SP", "first_name": "Ace", "last_name": "SP",
                "position": "P", "display_position": "SP", "role": "SP", "is_pitcher": 1,
                "ovr": 95, "rank": 95, "rarity_id": 4, "team_id": 2, "mlb_team_id": 2,
                "original_team_id": 2, "bats": "L", "throws": "L", "quantity": 1,
            }
            prof.data["inventory"]["9103"] = {
                "id": 9103, "item_id": 9103, "type_id": 0, "roster_player_id": 9103,
                "name": "Free Agent SP", "first_name": "Free", "last_name": "Agent",
                "position": "P", "display_position": "SP", "role": "SP", "is_pitcher": 1,
                "ovr": 70, "rank": 70, "rarity_id": 9, "team_id": 30, "mlb_team_id": 30,
                "original_team_id": 30, "bats": "R", "throws": "R", "quantity": 1,
            }
            prof.data["inventory"]["9104"] = {
                "id": 9104, "item_id": 9104, "type_id": 0, "roster_player_id": 9104,
                "name": "Legend SP", "first_name": "Legend", "last_name": "Player",
                "position": "P", "display_position": "SP", "role": "SP", "is_pitcher": 1,
                "ovr": 88, "rank": 88, "rarity_id": -2, "team_id": 32, "mlb_team_id": 32,
                "original_team_id": 32, "bats": "L", "throws": "R", "quantity": 1,
            }
            prof.save()
            router = Router(prof, RosterStore(), 10215)

            # Default (no filter_pos_name) highlights SP tab (index 1, after star/DD at 0)
            def_resp = parse_xml(
                router.dispatch("arena_squad.view_inventory", {}, {})[0]
            ).find("./response")
            self.assertEqual(def_resp.find("./current_tab").attrib["current_tab"], "1")

            # All 11 filter_pos_name tabs
            for idx, tab in enumerate(expected_tabs):
                resp = parse_xml(
                    router.dispatch("arena_squad.view_inventory", {"filter_pos_name": tab}, {})[0]
                ).find("./response")
                self.assertEqual(resp.find("./current_tab").attrib["current_tab"], str(idx + 1))
                self.assertEqual(
                    resp.find("./dynamic_filters").attrib["dynamic_pos_filter"],
                    ",".join(expected_tabs),
                )
                cards = resp.findall("./arena_cards/arena_card")
                self.assertGreater(len(cards), 0, f"expected cards for tab {tab}")
                for c in cards:
                    self.assertIn(c.attrib["bat_hand"], ("R", "L", "S"))
                    self.assertIn(c.attrib["throw_hand"], ("R", "L"))
                    tc = int(c.attrib["mlb_team_color"])
                    self.assertGreaterEqual(tc, 0)
                    self.assertLessEqual(tc, 30)
                    rid = int(c.attrib["rarity_id"])
                    self.assertGreaterEqual(rid, 0)
                    self.assertLessEqual(rid, 5)
                ovrs = [int(c.attrib["ovr"]) for c in cards]
                self.assertEqual(ovrs, sorted(ovrs, reverse=True))
                if tab == "SP":
                    by_card_id = {c.attrib["id"]: c.attrib for c in cards}
                    self.assertEqual(cards[0].attrib["id"], "9102")
                    self.assertEqual(cards[0].attrib["all_positions"], "0")
                    self.assertEqual(cards[0].attrib["bat_hand"], "L")
                    self.assertEqual(cards[0].attrib["throw_hand"], "L")
                    self.assertEqual(cards[0].attrib["mlb_team_color"], "2")
                    self.assertEqual(by_card_id["9103"]["mlb_team_color"], "30")
                    self.assertEqual(by_card_id["9103"]["rarity_id"], "5")
                    self.assertEqual(by_card_id["9104"]["mlb_team_color"], "30")
                    self.assertEqual(by_card_id["9104"]["rarity_id"], "0")
                elif tab == "CF":
                    self.assertEqual(cards[0].attrib["id"], "9101")
                    self.assertEqual(cards[0].attrib["all_positions"], "7")
                elif tab == "2B":
                    # Legacy IF card (1011) should appear under 2B via all_positions
                    self.assertIn("1011", [c.attrib["id"] for c in cards])
                elif tab == "LF":
                    # Legacy OF card (1013) should appear under LF via all_positions
                    self.assertIn("1013", [c.attrib["id"] for c in cards])

            # view_lineup returns <stats> and position display_order/bat_hand/team
            vl_resp = parse_xml(
                router.dispatch("arena_squad.view_lineup", {}, {})[0]
            ).find("./response")
            vl_stats = vl_resp.find("./arena_lineups/stats")
            self.assertIsNotNone(vl_stats)
            for stat_key in ("con", "pwr", "spd", "def", "pit", "ovr"):
                self.assertGreater(int(vl_stats.attrib[stat_key]), 0)
            for grp, expected_orders in (
                ("lineup", [str(i + 1) for i in range(9)]),
                ("bench", [str(i + 1) for i in range(5)]),
                ("starters", [str(i + 1) for i in range(5)]),
                ("relief", ["LRP", "MRP", "MRP", "MRP", "SU", "SU", "CP"]),
            ):
                pos_nodes = vl_resp.findall(f"./arena_lineups/{grp}/position")
                self.assertEqual([n.attrib["display_order"] for n in pos_nodes], expected_orders)
                for n in pos_nodes:
                    self.assertIn(n.attrib["bat_hand"], ("R", "L", "S"))
                    self.assertIn("team", n.attrib)

            # arena_home.panels returns matching <squad_stats>
            hp_resp = parse_xml(
                router.dispatch("arena_home.panels", {}, {})[0]
            ).find("./response")
            hp_stats = hp_resp.find("./squad_stats")
            self.assertIsNotNone(hp_stats)
            self.assertEqual(hp_stats.attrib, vl_stats.attrib)

            # Assign via roster_id -> persists cleanly without duplicates
            old_cf = prof.data["squad"]["lineup"][6]
            router.dispatch(
                "arena_squad.assign_player",
                {"arena_team_id": "10001", "roster_id": "9101", "slot": "6", "type": "lineup"},
                {},
            )
            reloaded = LocalProfile.from_name(tmp, "mysquad")
            self.assertEqual(reloaded.data["squad"]["lineup"][6], 9101)
            all_active = [cid for g in reloaded.data["squad"].values() for cid in g]
            self.assertEqual(len(all_active), len(set(all_active)))
            self.assertNotEqual(old_cf, 9101)

            # Assigning an already-active card swaps slots rather than duplicating
            slot0_before = reloaded.data["squad"]["lineup"][0]
            router = Router(reloaded, RosterStore(), 10215)
            router.dispatch(
                "arena_squad.assign_player",
                {"arena_team_id": "10001", "roster_id": "9101", "slot": "0", "type": "lineup"},
                {},
            )
            self.assertEqual(reloaded.data["squad"]["lineup"][0], 9101)
            self.assertEqual(reloaded.data["squad"]["lineup"][6], slot0_before)

            # swap_player between lineup & bench
            l1 = reloaded.data["squad"]["lineup"][1]
            b0 = reloaded.data["squad"]["bench"][0]
            router.dispatch(
                "arena_squad.swap_player",
                {"type1": "lineup", "type2": "bench", "slot_from": "1", "slot_to": "0"},
                {},
            )
            self.assertEqual(reloaded.data["squad"]["lineup"][1], b0)
            self.assertEqual(reloaded.data["squad"]["bench"][0], l1)

            # swap_position swaps two lineup slots when type1/type2 omitted
            l2 = reloaded.data["squad"]["lineup"][2]
            l3 = reloaded.data["squad"]["lineup"][3]
            router.dispatch("arena_squad.swap_position", {"slot_from": "2", "slot_to": "3"}, {})
            self.assertEqual(reloaded.data["squad"]["lineup"][2], l3)
            self.assertEqual(reloaded.data["squad"]["lineup"][3], l2)

            # generate_lineup promotes highest-OVR SP (9102) and CF (9101)
            gen_root = parse_xml(router.dispatch("arena_squad.generate_lineup", {}, {})[0])
            gen_sq = gen_root.find("./response/arena_lineups")
            lineup_ids = [int(p.attrib["id"]) for p in gen_sq.findall("./lineup/position")]
            starter_ids = [int(p.attrib["id"]) for p in gen_sq.findall("./starters/position")]
            self.assertIn(9101, lineup_ids)
            self.assertEqual(starter_ids[0], 9102)
            # Every lineup pos_value is unique in 1..9
            lineup_pvals = [int(p.attrib["pos_value"]) for p in gen_sq.findall("./lineup/position")]
            self.assertEqual(sorted(lineup_pvals), list(range(1, 10)))


class LiveLoopbackHttpTests(unittest.TestCase):
    def test_end_to_end_http_and_rosters(self):
        with tempfile.TemporaryDirectory() as tmp:
            roster_dir = Path(tmp) / "rosters"
            roster_dir.mkdir()
            (roster_dir / "services.xml").write_text("<services/>", encoding="utf-8")
            players_blob = b"BE53PLAYERS"
            rosters_blob = b"BE53ROSTERS"
            stats_blob = b"BE53STATS!!"
            zip_path = roster_dir / "live_roster.zip"
            _, _, expected_md5 = build_live_roster_zip(players_blob, rosters_blob, stats_blob, zip_path)
            expected_bytes = zip_path.read_bytes()

            httpd, state = create_server(
                port=0,
                fls_port=0,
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

                # content_update.latest LIVE_ROSTERS serves exact <content_update> schema
                with urllib.request.urlopen(f"{base}/content_updates/latest.xml?content_update_type=LIVE_ROSTERS", timeout=5) as resp:
                    root = parse_xml(resp.read())
                    cu = root.find("./response/content_update")
                    self.assertIsNotNone(cu)
                    for attr in ("id", "name", "description", "uuid", "created_at", "data_md5", "content_url"):
                        self.assertIn(attr, cu.attrib)
                    self.assertEqual(cu.attrib["data_md5"], expected_md5)
                    self.assertTrue(cu.attrib["content_url"].endswith("/content/live_roster.zip"))
                    file_url = cu.attrib["content_url"]
                with urllib.request.urlopen(file_url, timeout=5) as resp:
                    dl = resp.read()
                    self.assertEqual(dl, expected_bytes)
                    self.assertEqual(hashlib.md5(dl).hexdigest(), expected_md5)
                    with zipfile.ZipFile(io.BytesIO(dl), "r") as zf:
                        rdat = zf.read("roster.dat")
                        lp, lr, ls = struct.unpack_from(">III", rdat, 0)
                        self.assertEqual((lp, lr, ls), (len(players_blob), len(rosters_blob), len(stats_blob)))
                        self.assertEqual(rdat[12:], players_blob + rosters_blob + stats_blob)

                # content_update.latest PLAYER_RETIREMENTS returns empty <response/>
                with urllib.request.urlopen(f"{base}/content_updates/latest.xml?content_update_type=PLAYER_RETIREMENTS", timeout=5) as resp:
                    root = parse_xml(resp.read())
                    self.assertIsNone(root.find("./response/content_update"))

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
                httpd.fls_server.shutdown()
                httpd.shutdown()
                httpd.server_close()

    def test_dd_content_urls_logos_audio_team_and_original_teams(self):
        with tempfile.TemporaryDirectory() as tmp:
            httpd, state = create_server(
                port=0,
                fls_port=0,
                profile_dir=Path(tmp) / "profiles",
                profile_name="dd_live",
                online_id="DDPlayer",
            )
            port = httpd.server_address[1]
            t = threading.Thread(target=httpd.serve_forever, daemon=True)
            t.start()
            try:
                base = f"http://127.0.0.1:{port}"

                # post_update includes arena_teams & cloud_saves content_urls
                req = urllib.request.Request(f"{base}/mlb_login/post_update.xml", data=b"timezone=UTC", method="POST")
                with urllib.request.urlopen(req, timeout=5) as resp:
                    root = parse_xml(resp.read())
                urls = {n.attrib["name"]: n.text for n in root.findall("./response/content_urls/content_url")}
                self.assertEqual(urls["arena_teams"], f"{base}/arena_teams_data/")
                self.assertEqual(urls["cloud_saves"], f"{base}/cloud_saves_data/")

                # Missing logos return 404 (not 200 XML)
                for lpath in ("/arena_teams_data/10001/logo0.bin", "/logo0.bin"):
                    with self.assertRaises(urllib.error.HTTPError) as ctx:
                        urllib.request.urlopen(f"{base}{lpath}", timeout=5)
                    self.assertEqual(ctx.exception.code, 404)
                    ctx.exception.close()

                # Upload logo0 via multipart arena_team.upload_creation
                logo_bytes = b"\x01\x02\x03LOGO0DATA\xff"
                b = MLB15_MULTIPART_BOUNDARY.encode("ascii")
                body = (
                    b"--" + b + b"\r\n"
                    b'Content-Disposition: form-data; name="name"\r\n\r\n'
                    b"Local Champs\r\n"
                    b"--" + b + b"\r\n"
                    b'Content-Disposition: form-data; name="logo0"; filename="logo0.bin"\r\n'
                    b"Content-Type: application/octet-stream\r\n\r\n"
                    + logo_bytes + b"\r\n"
                    b"--" + b + b"--\r\n"
                )
                up_req = urllib.request.Request(
                    f"{base}/arena_teams/upload_creation.xml",
                    data=body,
                    headers={"Content-Type": f"multipart/form-data; boundary={MLB15_MULTIPART_BOUNDARY}"},
                    method="POST",
                )
                with urllib.request.urlopen(up_req, timeout=5) as resp:
                    self.assertEqual(resp.status, 200)

                # Both prefixed and bare logo0.bin now return exact binary bytes
                for lpath in ("/arena_teams_data/10001/logo0.bin", "/logo0.bin"):
                    with urllib.request.urlopen(f"{base}{lpath}", timeout=5) as resp:
                        self.assertEqual(resp.status, 200)
                        self.assertEqual(resp.headers.get("Content-Type"), "application/octet-stream")
                        self.assertEqual(resp.read(), logo_bytes)

                # arena_audio.view returns <teams total="20"> and <locations total="20">
                with urllib.request.urlopen(f"{base}/arena_audio/view.xml", timeout=5) as resp:
                    root = parse_xml(resp.read())
                teams = root.find("./response/teams")
                locs = root.find("./response/locations")
                self.assertEqual(teams.attrib["total"], "20")
                self.assertEqual(locs.attrib["total"], "20")
                self.assertEqual(len(teams.findall("./team")), 20)
                self.assertEqual(len(locs.findall("./location")), 20)
                self.assertIn("index", teams.find("./team").attrib)
                self.assertIn("name", teams.find("./team").attrib)

                # arena_team.view before creation is empty <response/>
                with urllib.request.urlopen(f"{base}/arena_teams/view.xml?player_id=10001", timeout=5) as resp:
                    root = parse_xml(resp.read())
                self.assertIsNone(root.find("./response/arena_team"))
                self.assertIsNone(root.find("./response/arena_players"))

                # Create team so arena_team.view returns both <arena_team> and <arena_players>
                creq = urllib.request.Request(
                    f"{base}/arena_teams/create.xml",
                    data=urllib.parse.urlencode({"name": "Local Champs", "location": "Local", "abbreviation": "LCH"}).encode("utf-8"),
                    method="POST",
                )
                with urllib.request.urlopen(creq, timeout=5) as resp:
                    croot = parse_xml(resp.read())
                self.assertIsNotNone(croot.find("./response/arena_team"))
                _assert_valid_arena_players(self, croot.find("./response/arena_players"), expected_total=26)

                # arena_team.view includes budget, rating_escrow, uuid, dh_enabled + <arena_players>
                with urllib.request.urlopen(f"{base}/arena_teams/view.xml?player_id=10001", timeout=5) as resp:
                    root = parse_xml(resp.read())
                at = root.find("./response/arena_team")
                for attr in ("budget", "rating_escrow", "uuid", "dh_enabled"):
                    self.assertIn(attr, at.attrib)
                self.assertIn(at.attrib["dh_enabled"], ("true", "false"))
                _assert_valid_arena_players(self, root.find("./response/arena_players"), expected_total=26)

                # mlb_players.original_teams returns <original_teams count="0"/>
                with urllib.request.urlopen(f"{base}/mlb_players/original_teams.xml", timeout=5) as resp:
                    root = parse_xml(resp.read())
                ot = root.find("./response/original_teams")
                self.assertIsNotNone(ot)
                self.assertEqual(ot.attrib["count"], "0")
            finally:
                httpd.fls_server.shutdown()
                httpd.shutdown()
                httpd.server_close()


class FLSProtocolTests(unittest.TestCase):
    def test_aes256_ecb_fips197_vector(self):
        # FIPS-197 Appendix C.3 AES-256 test vector
        key = bytes.fromhex("000102030405060708090a0b0c0d0e0f101112131415161718191a1b1c1d1e1f")
        pt = bytes.fromhex("00112233445566778899aabbccddeeff")
        expected_ct = bytes.fromhex("8ea2b7ca516745bfeafc49904b496089")
        cipher = AES256ECB(key)
        self.assertEqual(cipher.encrypt_block(pt), expected_ct)
        self.assertEqual(cipher.decrypt_block(expected_ct), pt)
        # Exact 16-byte multiple must NOT add an extra padding block
        self.assertEqual(len(cipher.encrypt_padded(pt)), 16)
        self.assertEqual(len(cipher.encrypt_padded(b"abc")), 16)

    def test_fls_hello_handshake(self):
        with tempfile.TemporaryDirectory() as tmp:
            httpd, state = create_server(
                port=0,
                fls_port=0,
                profile_dir=Path(tmp) / "profiles",
                profile_name="fls_test",
                online_id="TestGuy",
            )
            http_port = httpd.server_address[1]
            t = threading.Thread(target=httpd.serve_forever, daemon=True)
            t.start()
            try:
                base = f"http://127.0.0.1:{http_port}"
                req = urllib.request.Request(f"{base}/mlb_logins/login.xml", data=b"platform=PS3", method="POST")
                with urllib.request.urlopen(req, timeout=5) as resp:
                    root = parse_xml(resp.read())
                fls_node = root.find("./response/fls_data")
                fls_host = fls_node.attrib["server_address"]
                fls_port = int(fls_node.attrib["server_port"])
                fls_key = fls_node.attrib["server_private_key"]
                self.assertNotEqual(fls_port, http_port)
                self.assertEqual(len(fls_key), 32)

                cipher = AES256ECB(fls_key)
                with socket.create_connection((fls_host, fls_port), timeout=5) as sock:
                    hello_xml = (
                        b'<?xml version="1.0" encoding="utf-8"?>'
                        b'<message layer="989fls">'
                        b'<Hello session_uuid="abc" player_id="100001" username="TestGuy"/>'
                        b'</message>'
                    )
                    sock.sendall(frame_packet(cipher, hello_xml))

                    hdr = sock.recv(2)
                    self.assertEqual(len(hdr), 2)
                    reply_len = struct.unpack(">H", hdr)[0]
                    wire_len = (reply_len + 15) & ~15
                    ct = b""
                    while len(ct) < wire_len:
                        chunk = sock.recv(wire_len - len(ct))
                        self.assertTrue(chunk)
                        ct += chunk
                    reply_xml = cipher.decrypt(ct).rstrip(b"\x00").decode("utf-8")
                    reply_root = ET.fromstring(reply_xml)
                    self.assertEqual(reply_root.tag, "message")
                    self.assertEqual(reply_root.attrib.get("layer"), "989fls")
                    self.assertIsNotNone(reply_root.find("./Hello"))

                    # Send PluginRegister, Keepalive (no reply), and disconnect
                    sock.sendall(frame_packet(
                        cipher,
                        b'<?xml version="1.0" encoding="utf-8"?>'
                        b'<message layer="989fls"><PluginRegister Layer="MLBAM" ServiceClass="MLB"/></message>',
                    ))
                    sock.sendall(frame_packet(
                        cipher,
                        b'<?xml version="1.0" encoding="utf-8"?>'
                        b'<message layer="989fls"><Keepalive/></message>',
                    ))
                    sock.sendall(frame_packet(
                        cipher,
                        b'<?xml version="1.0" encoding="utf-8"?>'
                        b'<message layer="989fls"><disconnect/></message>',
                    ))

                with urllib.request.urlopen(f"{base}/health", timeout=5) as resp:
                    health = json.loads(resp.read().decode("utf-8"))
                self.assertEqual(health["fls_port"], fls_port)
                self.assertGreaterEqual(health["fls_hellos"], 1)
            finally:
                httpd.fls_server.shutdown()
                httpd.shutdown()
                httpd.server_close()


class DiscExtractorTests(unittest.TestCase):
    def test_wad_hash_matches_bcus00236(self):
        self.assertEqual(wad_hash(r"frontend\services.xml"), 0x69015DFD)
        self.assertEqual(wad_hash("frontend/item_data.xml"), 0xE731EFE9)
        self.assertEqual(wad_hash(r"FRONTEND\STATS\PLAYERS_PS3.BIN"), wad_hash("frontend/stats/players_ps3.bin"))

    def test_build_live_roster_zip_layout(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "live_roster.zip"
            p, r, s = b"BE53P", b"BE53RO", b"BE53STA"
            raw_len, zip_len, md5 = build_live_roster_zip(p, r, s, out)
            self.assertEqual(raw_len, 12 + len(p) + len(r) + len(s))
            self.assertGreater(zip_len, 0)
            self.assertEqual(md5, hashlib.md5(out.read_bytes()).hexdigest())
            with zipfile.ZipFile(out, "r") as zf:
                self.assertEqual(zf.namelist(), ["roster.dat"])
                data = zf.read("roster.dat")
                self.assertEqual(struct.unpack_from(">III", data, 0), (len(p), len(r), len(s)))
                self.assertEqual(data[12:], p + r + s)

    def test_pure_aes128_cbc_fips197_vector(self):
        # FIPS-197 Appendix B / C.1 AES-128 test vector
        key = bytes.fromhex("000102030405060708090a0b0c0d0e0f")
        pt = bytes.fromhex("00112233445566778899aabbccddeeff")
        ct = bytes.fromhex("69c4e0d86a7b0430d8cdb78070b4c55a")
        cipher = _PureAES128Decryptor(key)
        self.assertEqual(cipher.decrypt_block(ct), pt)
        iv = bytes(range(16))
        self.assertEqual(cipher.decrypt_cbc(ct, iv), bytes(a ^ b for a, b in zip(pt, iv)))

    def test_load_roster_players_and_real_pack_stacking(self):
        def _make_rec(first, last, pos_code, role_code, jersey, throws_l, player_id, online_id):
            rec = bytearray(0x8E)
            up4 = ((jersey & 0x7F) << 25) | (1 if throws_l else 0)
            sp = ((pos_code & 0xF) << 11) | ((role_code & 0x7) << 8)
            struct.pack_into(">I", rec, 16, up4)
            struct.pack_into(">i", rec, 24, sp)
            struct.pack_into(">H", rec, 28, player_id)
            rec[36:36 + len(first)] = first.encode("latin1")
            rec[52:52 + len(last)] = last.encode("latin1")
            struct.pack_into(">I", rec, 107, online_id)
            return bytes(rec)

        def _make_att(ovr, con_r, con_l, pow_r, pow_l):
            att = bytearray(38)
            att[3] = ovr
            att[4] = con_r
            att[5] = con_l
            att[6] = pow_r
            att[7] = pow_l
            return bytes(att)

        players_bin = bytearray(b"BE53\x00\x00\x00\x00")
        players_bin += b"[DATA]PLR_PROFS\x00" + b"\x00\x00\x00\x00\x00\x00" + struct.pack(">I", 3)
        players_bin += _make_rec("Test", "Ace", 0, 0, 22, True, 14001, 900001)       # SP #22 L
        players_bin += _make_rec("Minor", "Filler", 3, 0, 9, False, 14003, 0)        # online_id==0 -> MUST be filtered out!
        players_bin += _make_rec("Test", "Slugger", 7, 0, 27, False, 14002, 900002)  # CF #27 R
        players_bin += b"PLR_ATT\x00" + b"\x00" * 8 + struct.pack(">I", 3)
        players_bin += _make_att(95, 60, 58, 55, 52)
        players_bin += _make_att(50, 40, 40, 30, 30)
        players_bin += _make_att(98, 92, 88, 94, 90)

        with tempfile.TemporaryDirectory() as tmp:
            zip_path = Path(tmp) / "live_roster.zip"
            build_live_roster_zip(bytes(players_bin), b"BE53R", b"BE53S", zip_path)
            loaded = load_roster_players(zip_path)
            self.assertEqual(len(loaded), 2)
            ace, slugger = loaded
            self.assertEqual((ace["first_name"], ace["last_name"], ace["position"], ace["role"]), ("Test", "Ace", "P", "SP"))
            self.assertEqual((ace["roster_player_id"], ace["online_id"], ace["ovr"], ace["rarity_id"], ace["jersey_number"], ace["throws"]), (14001, 900001, 95, 4, 22, "L"))
            self.assertEqual(ace["actionshot_handle"], "Ace_Test")
            self.assertTrue(ace["has_actionshot"])
            self.assertEqual((slugger["first_name"], slugger["last_name"], slugger["position"], slugger["role"]), ("Test", "Slugger", "CF", ""))
            self.assertEqual((slugger["roster_player_id"], slugger["online_id"], slugger["ovr"], slugger["rarity_id"], slugger["jersey_number"], slugger["throws"]), (14002, 900002, 98, 4, 27, "R"))
            self.assertEqual(slugger["actionshot_handle"], "Slugger_Test")

            # mlb_players.original_teams emits real 16-bit roster_player_id -> team_id + actionshot_handle
            rosters = RosterStore(tmp)
            prof = LocalProfile.from_name(tmp, "real_test")
            router = Router(prof, rosters, 10215)
            ot_root = parse_xml(router.dispatch("mlb_players.original_teams", {}, {})[0])
            ot = ot_root.find("./response/original_teams")
            self.assertEqual(ot.attrib["count"], "2")
            ot_players = {p.attrib["roster_player_id"]: p.attrib for p in ot.findall("./player")}
            self.assertEqual(ot_players["14001"]["actionshot_handle"], "Ace_Test")
            self.assertEqual(ot_players["14002"]["actionshot_handle"], "Slugger_Test")

            # Verify open_pack uses real players and stacks duplicate quantities in inventory
            pulled1 = prof.open_pack(10081, roster_players=loaded)
            self.assertEqual(len(pulled1), 6)
            self.assertTrue({c["id"] for c in pulled1}.issubset({14001, 14002}))
            # At least one card was pulled multiple times -> quantity > 1 in inventory
            inv_qty = int(prof.data["inventory"].get("14001", {}).get("quantity", 0)) + int(prof.data["inventory"].get("14002", {}).get("quantity", 0))
            self.assertEqual(inv_qty, 6)

            # Verify create_postgame_picks also uses real players
            cands, win_idx = prof.create_postgame_picks(roster_players=loaded)
            self.assertEqual(len(cands), 10)
            self.assertEqual(win_idx, 9)
            inv_qty2 = int(prof.data["inventory"].get("14001", {}).get("quantity", 0)) + int(prof.data["inventory"].get("14002", {}).get("quantity", 0))
            self.assertEqual(inv_qty2, 7)


    def test_real_live_roster_handedness_and_attributes(self):
        zip_path = Path(__file__).resolve().parent / "content" / "live_roster.zip"
        if not zip_path.is_file():
            self.skipTest("server/content/live_roster.zip not present")
        players = load_roster_players(zip_path)
        by_name = {(p["first_name"], p["last_name"]): p for p in players}
        expected = {
            ("Lucas", "Duda"): ("L", "R"),
            ("Kendrys", "Morales"): ("S", "R"),
            ("Clayton", "Kershaw"): ("L", "L"),
            ("Carlos", "Carrasco"): ("R", "R"),
        }
        for key, (bats, throws) in expected.items():
            self.assertIn(key, by_name, f"missing {key} in live_roster.zip")
            p = by_name[key]
            self.assertEqual((p["bats"], p["throws"]), (bats, throws), f"wrong B/T for {key}")
            self.assertGreater(p["speed"], 0, f"expected speed > 0 for {key}")
            self.assertGreater(p["fielding_ability"], 0, f"expected fielding_ability > 0 for {key}")

    def test_universal_profile_tutorial_screens_persist(self):
        with tempfile.TemporaryDirectory() as tmp:
            rosters = RosterStore(None)
            prof = LocalProfile.from_name(tmp, "tut_test")
            router = Router(prof, rosters, 10215)

            # 1. Fresh profile returns <universal_profile> and empty <tutorial_screens/> directly under <response>
            for route in ("universal_profile.view", "universal_profile.update"):
                root = parse_xml(router.dispatch(route, {}, {})[0])
                resp = root.find("./response")
                self.assertIsNotNone(resp.find("./universal_profile"))
                ts = resp.find("./tutorial_screens")
                self.assertIsNotNone(ts)
                self.assertEqual(ts.findall("./screen"), [])

            # 2. universal_profile.update with seen screens persists and echoes them back
            payload = (
                '<response><universal_profile player_id="10001"/>'
                '<tutorial_screens>'
                '<screen name="dd_NavDiamondDynasty"/>'
                '<screen name="dd_MySquad"/>'
                '</tutorial_screens></response>'
            )
            root = parse_xml(router.dispatch("universal_profile.update", {"data": payload}, {})[0])
            screens = [s.attrib["name"] for s in root.findall("./response/tutorial_screens/screen")]
            self.assertEqual(screens, ["dd_NavDiamondDynasty", "dd_MySquad"])

            # 3. Empty <tutorial_screens/> does not wipe out already-saved screens (union merge)
            empty_payload = '<response><universal_profile player_id="10001"/><tutorial_screens/></response>'
            root = parse_xml(router.dispatch("universal_profile.update", {"data": empty_payload}, {})[0])
            screens = [s.attrib["name"] for s in root.findall("./response/tutorial_screens/screen")]
            self.assertEqual(screens, ["dd_NavDiamondDynasty", "dd_MySquad"])

            # 4. universal_profile.update_lite with files["data"] merges without duplicates
            lite_bytes = (
                b'<response><tutorial_screens>'
                b'<screen name="dd_MySquad"/>'
                b'<screen name="dd_PlayNowVsCPU"/>'
                b'</tutorial_screens></response>'
            )
            root = parse_xml(router.dispatch("universal_profile.update_lite", {}, {"data": {"data": lite_bytes}})[0])
            screens = [s.attrib["name"] for s in root.findall("./response/tutorial_screens/screen")]
            self.assertEqual(screens, ["dd_NavDiamondDynasty", "dd_MySquad", "dd_PlayNowVsCPU"])

            # 5. Reloading from disk preserves all 3 screens
            prof2 = LocalProfile.from_name(tmp, "tut_test")
            router2 = Router(prof2, rosters, 10215)
            root2 = parse_xml(router2.dispatch("universal_profile.view", {}, {})[0])
            screens2 = [s.attrib["name"] for s in root2.findall("./response/tutorial_screens/screen")]
            self.assertEqual(screens2, ["dd_NavDiamondDynasty", "dd_MySquad", "dd_PlayNowVsCPU"])

            # 6. Malformed XML does not raise or corrupt saved screens
            root3 = parse_xml(router2.dispatch("universal_profile.update", {"data": "<broken><xml"}, {})[0])
            screens3 = [s.attrib["name"] for s in root3.findall("./response/tutorial_screens/screen")]
            self.assertEqual(screens3, ["dd_NavDiamondDynasty", "dd_MySquad", "dd_PlayNowVsCPU"])


if __name__ == "__main__":
    unittest.main()
