"""Unit and loopback end-to-end tests for MLB 15 local server (BCUS00236)."""

import base64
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
import zlib
from pathlib import Path

SERVER_DIR = Path(__file__).resolve().parent
if str(SERVER_DIR) not in sys.path:
    sys.path.insert(0, str(SERVER_DIR))

from dd import (
    ARENA_ATTRIBUTE_NAMES,
    SYNTHETIC_STARTER_IDS,
    LocalProfile,
    _hsv_to_ps3,
    build_real_starter_squad,
    default_team,
    mlb_cpu_team_xml,
    xi_team_xml,
)
from extract_disc_assets import _PureAES128Decryptor, build_live_roster_zip, wad_hash
from fls import AES256ECB, frame_packet
from rosters import _MINOR_TO_MLB_TEAM, RosterStore, load_roster_players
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
        elif p.attrib["is_active"] == "true":
            # Active position players must emit pitching_role="0" pitching_position="0"
            # so func_00729708 does not skip them when building active roster slots 30..69.
            testcase.assertEqual(p.attrib.get("pitching_role"), "0")
            testcase.assertEqual(p.attrib.get("pitching_position"), "0")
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
            self.assertIn(arena_cards[0].attrib["in_squad"], ("0", "1"))
            self.assertIn("display_position", arena_cards[0].attrib)
            self.assertIn("rank", arena_cards[0].attrib)
            self.assertEqual(arena_cards[0].attrib["all_positions"], "0")

            # Post-game card picks returns 10 <arena_card>s + <final_result result="R" last="L"/> (0..9, R != L)
            before_picks = len(prof2.data["inventory"])
            picks_root = parse_xml(router2.dispatch("arena_player.create_picks", {"game_id": "g1"}, {})[0])
            pick_cards = picks_root.findall("./response/arena_cards/arena_card")
            self.assertEqual(len(pick_cards), 10)
            fr = picks_root.find("./response/final_result")
            res_idx = int(fr.attrib["result"])
            last_idx = int(fr.attrib["last"])
            self.assertTrue(0 <= res_idx <= 9)
            self.assertTrue(0 <= last_idx <= 9)
            self.assertNotEqual(res_idx, last_idx)
            self.assertEqual(len(prof2.data["inventory"]), before_picks + 1)
            self.assertIn(pick_cards[res_idx].attrib["id"], prof2.data["inventory"])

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
                    for starter_id in prof.data["squad"]["starters"]:
                        self.assertEqual(by_card_id[str(starter_id)]["in_squad"], "1")
                    for bench_sp_id in ("9102", "9103", "9104"):
                        self.assertEqual(by_card_id[bench_sp_id]["in_squad"], "0")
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
                    self.assertEqual(n.attrib["in_squad"], "1")

            # arena_home.panels returns matching <squad_stats> and 9 populated <roster>/<position> badges
            hp_resp = parse_xml(
                router.dispatch("arena_home.panels", {}, {})[0]
            ).find("./response")
            hp_stats = hp_resp.find("./squad_stats")
            self.assertIsNotNone(hp_stats)
            self.assertEqual(hp_stats.attrib, vl_stats.attrib)

            # Verify FA/Legend team ID (32) clamps to 30 in home_panels_roster_xml
            legend_id = str(prof.data["squad"]["lineup"][0])
            orig_mlb_team_id = prof.data["inventory"][legend_id].get("mlb_team_id")
            orig_team_id = prof.data["inventory"][legend_id].get("team_id")
            prof.data["inventory"][legend_id]["mlb_team_id"] = 32
            prof.data["inventory"][legend_id]["team_id"] = 32
            try:
                hp_resp = parse_xml(
                    router.dispatch("arena_home.panels", {}, {})[0]
                ).find("./response")
                hp_roster = hp_resp.find("./roster")
                self.assertIsNotNone(hp_roster)
                self.assertEqual(int(hp_roster.attrib["count"]), 9)
                badges = hp_roster.findall("./position")
                self.assertEqual(len(badges), 9)
                self.assertEqual([int(b.attrib["pos_value"]) for b in badges], list(range(9)))
                self.assertEqual(int(badges[0].attrib["id"]), int(prof.data["squad"]["starters"][0]))
                for b in badges:
                    self.assertTrue(b.attrib.get("name"))
                    self.assertGreater(int(b.attrib["ovr"]), 0)
                    self.assertGreater(int(b.attrib["roster_id"]), 0)
                    quality = int(b.attrib["quality"])
                    team = int(b.attrib["team"])
                    self.assertTrue(0 <= quality <= 4, f"quality out of range: {quality}")
                    self.assertTrue(0 <= team <= 30, f"team out of range: {team}")
                # Catcher (lineup[0]) with mlb_team_id=32 must clamp team to 30
                catcher_badge = next(b for b in badges if int(b.attrib["id"]) == int(legend_id))
                self.assertEqual(catcher_badge.attrib["team"], "30")
                self.assertEqual(catcher_badge.attrib["mlb_team_color"], "30")
                self.assertEqual(catcher_badge.attrib["mlb_team_id"], "32")
            finally:
                if orig_mlb_team_id is None:
                    prof.data["inventory"][legend_id].pop("mlb_team_id", None)
                else:
                    prof.data["inventory"][legend_id]["mlb_team_id"] = orig_mlb_team_id
                if orig_team_id is None:
                    prof.data["inventory"][legend_id].pop("team_id", None)
                else:
                    prof.data["inventory"][legend_id]["team_id"] = orig_team_id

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

            # Assigning 9102 into starters slot 0 flips in_squad flags for 9102 and the displaced starter
            old_sp0 = reloaded.data["squad"]["starters"][0]
            router.dispatch(
                "arena_squad.assign_player",
                {"arena_team_id": "10001", "roster_id": "9102", "slot": "0", "type": "starters"},
                {},
            )
            sp_after = {
                c.attrib["id"]: c.attrib["in_squad"]
                for c in parse_xml(
                    router.dispatch("arena_squad.view_inventory", {"filter_pos_name": "SP"}, {})[0]
                ).findall("./response/arena_cards/arena_card")
            }
            self.assertEqual(sp_after["9102"], "1")
            self.assertEqual(sp_after[str(old_sp0)], "0")

            # inventory.view player cards emit "1"/"0" matching squad membership
            squad_ids_now = {str(cid) for g in reloaded.data["squad"].values() for cid in g}
            inv_cards = parse_xml(
                router.dispatch("inventory.view", {"type_id": "0", "per_page": "200"}, {})[0]
            ).findall("./response/items/item")
            self.assertGreater(len(inv_cards), 0)
            for item in inv_cards:
                expected = "1" if item.attrib["id"] in squad_ids_now else "0"
                self.assertEqual(item.attrib["in_squad"], expected)

            # arena_collection.view emits "1"/"0" for in_squad
            prev_roster = router.roster_players
            router.roster_players = [
                reloaded.data["inventory"]["9102"],
                reloaded.data["inventory"][str(old_sp0)],
            ]
            try:
                col_in = parse_xml(
                    router.dispatch("arena_collection.view", {"team_id": "2"}, {})[0]
                ).findall("./response/arena_cards/arena_card")
                self.assertEqual([(c.attrib["id"], c.attrib["in_squad"]) for c in col_in], [("9102", "1")])
                col_out = parse_xml(
                    router.dispatch("arena_collection.view", {"team_id": "1"}, {})[0]
                ).findall("./response/arena_cards/arena_card")
                self.assertGreater(len(col_out), 0)
                col_out_map = {c.attrib["id"]: c.attrib["in_squad"] for c in col_out}
                self.assertEqual(col_out_map[str(old_sp0)], "0")
                for cid, val in col_out_map.items():
                    self.assertEqual(val, "1" if cid in squad_ids_now else "0")
            finally:
                router.roster_players = prev_roster

            # feed_cards and create_picks emit "0" for in_squad
            feed_cards = parse_xml(
                router.dispatch("arena_player.feed_cards", {}, {})[0]
            ).findall("./response/arena_cards/arena_card")
            self.assertGreater(len(feed_cards), 0)
            for c in feed_cards:
                self.assertEqual(c.attrib["in_squad"], "0")

            pick_cards = parse_xml(
                router.dispatch("arena_player.create_picks", {"game_id": "g_insquad"}, {})[0]
            ).findall("./response/arena_cards/arena_card")
            self.assertEqual(len(pick_cards), 10)
            for c in pick_cards:
                self.assertEqual(c.attrib["in_squad"], "0")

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

            # Verify create_postgame_picks also uses real players (10 slots, distinct result/last)
            cands, win_idx, last_idx = prof.create_postgame_picks(roster_players=loaded)
            self.assertEqual(len(cands), 10)
            self.assertTrue(0 <= win_idx <= 9)
            self.assertTrue(0 <= last_idx <= 9)
            self.assertNotEqual(win_idx, last_idx)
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

    def test_minor_league_team_affiliation_mapping(self):
        for label, tier in (
            ("AAA", range(34, 64)),
            ("AA", range(64, 94)),
            ("A", range(94, 124)),
        ):
            mapped = [_MINOR_TO_MLB_TEAM[t] for t in tier]
            self.assertEqual(sorted(mapped), list(range(30)), f"{label} tier is not bijective onto 0..29")

        zip_path = Path(__file__).resolve().parent / "content" / "live_roster.zip"
        if not zip_path.is_file():
            self.skipTest("server/content/live_roster.zip not present")
        players = load_roster_players(zip_path)
        by_rid = {p["roster_player_id"]: p for p in players}

        garcia = by_rid[15458]
        self.assertEqual(
            (garcia["team_id"], garcia["mlb_team_id"], garcia["original_team_id"]),
            (24, 24, 24),
        )
        peralta = by_rid[15498]
        self.assertEqual(
            (peralta["team_id"], peralta["mlb_team_id"], peralta["original_team_id"]),
            (25, 25, 25),
        )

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


class DiamondDynastyPlayTests(unittest.TestCase):
    def test_vscpu_values_schema_and_live_roster_ratings(self):
        zip_path = Path(__file__).resolve().parent / "content" / "live_roster.zip"
        rosters = RosterStore(zip_path.parent) if zip_path.is_file() else RosterStore()
        with tempfile.TemporaryDirectory() as tmp:
            prof = LocalProfile.from_name(tmp, "vscpu_test")
            router = Router(prof, rosters, 10215)
            raw, ok = router.dispatch("mlb_players.vscpu_values", {}, {})
            self.assertTrue(ok)
            root = parse_xml(raw)
            self.assertEqual(root.find("./status/id").text, "0")
            vs = root.find("./response/vscpu_value")
            self.assertIsNotNone(vs)

            skill_levels = vs.findall("./skill_level")
            self.assertEqual(
                [s.attrib["name"] for s in skill_levels],
                ["Rookie", "Veteran", "All-Star", "Hall of Fame", "Legend"],
            )
            req_attrs = (
                "team_id", "division", "win_value", "loss_value", "record",
                "team_avg", "team_era", "con_val", "pwr_val", "spd_val",
                "def_val", "pit_val", "bat_val", "ovr_val",
                "common", "bronze", "silver", "gold", "diamond",
            )
            for sk in skill_levels:
                teams = sk.findall("./team")
                self.assertEqual(len(teams), 30)
                self.assertEqual([int(t.attrib["team_id"]) for t in teams], list(range(30)))
                for t in teams:
                    for attr in req_attrs:
                        self.assertIn(attr, t.attrib)
                        self.assertTrue(str(t.attrib[attr]).strip(), f"empty {attr}")
                    odds_sum = sum(int(t.attrib[k]) for k in ("common", "bronze", "silver", "gold", "diamond"))
                    self.assertEqual(odds_sum, 100)
                    for rkey in ("con_val", "pwr_val", "spd_val", "def_val", "pit_val", "bat_val", "ovr_val"):
                        val = int(t.attrib[rkey])
                        self.assertTrue(40 <= val <= 99, f"{rkey}={val} out of range for team {t.attrib['team_id']}")

    def test_find_xi_teams_opponent_view_and_profile(self):
        with tempfile.TemporaryDirectory() as tmp:
            prof = LocalProfile.from_name(tmp, "xi_test")
            router = Router(prof, RosterStore(), 10215)

            raw, ok = router.dispatch("arena_team.find_xi_teams", {}, {})
            self.assertTrue(ok)
            vs = parse_xml(raw).find("./response/vscpu_value")
            self.assertIsNotNone(vs)
            skill_levels = vs.findall("./skill_level")
            self.assertEqual(len(skill_levels), 5)
            req_attrs = (
                "team_id", "player_id", "team_name", "team_location", "team_user",
                "team_tier", "team_rating", "win_value", "loss_value", "record",
                "team_avg", "team_era", "bat_val", "pit_val", "def_val", "ovr_val",
                "con_val", "pwr_val", "spd_val", "common", "bronze", "silver", "gold", "diamond",
            )
            for sk in skill_levels:
                teams = sk.findall("./team")
                self.assertEqual([int(t.attrib["team_id"]) for t in teams], list(range(20001, 20007)))
                for t in teams:
                    for attr in req_attrs:
                        self.assertIn(attr, t.attrib)
                        self.assertTrue(str(t.attrib[attr]).strip(), f"empty {attr}")
                    self.assertEqual(sum(int(t.attrib[k]) for k in ("common", "bronze", "silver", "gold", "diamond")), 100)

            # Opponent arena_team.view returns valid 25-man active CPU squad
            opp_raw, ok = router.dispatch("arena_team.view", {"player_id": "20001"}, {})
            self.assertTrue(ok)
            opp_root = parse_xml(opp_raw)
            self.assertEqual(opp_root.find("./response/arena_team").attrib["id"], "20001")
            _assert_valid_arena_players(self, opp_root.find("./response/arena_players"), expected_total=25)

            # Opponent universal_profile.view returns CPU opponent metadata
            up_raw, ok = router.dispatch("universal_profile.view", {"player_id": "20001"}, {})
            self.assertTrue(ok)
            up = parse_xml(up_raw).find("./response/universal_profile")
            self.assertEqual(up.attrib["player_id"], "20001")
            self.assertEqual(up.attrib["username"], "CPU_EmeraldAces")
            self.assertEqual(up.attrib["rating"], "1280")

    def test_arena_teams_data_xml_endpoints_http(self):
        with tempfile.TemporaryDirectory() as tmp:
            httpd, state = create_server(
                port=0,
                fls_port=0,
                profile_dir=Path(tmp) / "profiles",
                profile_name="teamxml_http",
                online_id="TeamXmlUser",
            )
            port = httpd.server_address[1]
            t = threading.Thread(target=httpd.serve_forever, daemon=True)
            t.start()
            try:
                base = f"http://127.0.0.1:{port}"
                for tid in (10001, 20001, 99999):
                    with urllib.request.urlopen(f"{base}/arena_teams_data/{tid}/team.xml", timeout=5) as resp:
                        self.assertEqual(resp.status, 200)
                        self.assertIn("application/xml", resp.headers.get("Content-Type", ""))
                        root = parse_xml(resp.read())
                        self.assertEqual(root.find("./status/id").text, "0")
                        at = root.find("./response/arena_team")
                        self.assertIsNotNone(at)
                        self.assertEqual(int(at.attrib["id"]), tid)
                        for hsv in (
                            "primary_hue", "primary_saturation", "primary_brightness",
                            "secondary_hue", "secondary_saturation", "secondary_brightness",
                            "tertiary_hue", "tertiary_saturation", "tertiary_brightness",
                        ):
                            self.assertIn(hsv, at.attrib)

                for ppath in ("/arena_teams_data/10001/player.xml", "/player.xml"):
                    with urllib.request.urlopen(f"{base}{ppath}", timeout=5) as resp:
                        self.assertEqual(resp.status, 200)
                        raw = resp.read()
                        self.assertLess(len(raw), 8192)
                        root = parse_xml(raw)
                        self.assertEqual(root.find("./status/id").text, "0")
                        self.assertIsNotNone(root.find("./response/arena_players"))

                # XI CPU team default logo returns 200 with ETag, decompresses to 36084B (0x8CF4), and honors 304
                with urllib.request.urlopen(f"{base}/arena_teams_data/20001/logo0.bin", timeout=5) as resp:
                    self.assertEqual(resp.status, 200)
                    etag = resp.headers.get("ETag", "").strip('"')
                    self.assertTrue(etag)
                    logo_bytes = resp.read()
                    self.assertEqual(len(zlib.decompress(logo_bytes)), 36084)

                req_304 = urllib.request.Request(
                    f"{base}/arena_teams_data/20001/logo0.bin",
                    headers={"If-None-Match": etag},
                )
                with self.assertRaises(urllib.error.HTTPError) as ctx304:
                    urllib.request.urlopen(req_304, timeout=5)
                self.assertEqual(ctx304.exception.code, 304)
                ctx304.exception.close()

                # Unused XI logo slot and unknown team logo still return 404 cleanly
                for missing_path in (
                    "/arena_teams_data/20001/logo3.bin",
                    "/arena_teams_data/99999/logo0.bin",
                ):
                    with self.assertRaises(urllib.error.HTTPError) as ctx:
                        urllib.request.urlopen(f"{base}{missing_path}", timeout=5)
                    self.assertEqual(ctx.exception.code, 404)
                    ctx.exception.close()

                self.assertEqual(state.unhandled_routes, [])
            finally:
                httpd.fls_server.shutdown()
                httpd.shutdown()
                httpd.server_close()

    def test_cpu_game_lifecycle_no_double_settle(self):
        with tempfile.TemporaryDirectory() as tmp:
            prof = LocalProfile.from_name(tmp, "game_life", stubs=1000)
            prof.data["team"]["created"] = True
            prof.save()
            router = Router(prof, RosterStore(), 10215)

            start_raw, ok = router.dispatch(
                "game_player.create_game_and_join_server_cpu",
                {
                    "game[host_player_id]": "10001",
                    "game[host_team_id]": "10001",
                    "game[remote_player_id]": "20001",
                    "game[remote_team_id]": "20001",
                    "game[game_type]": "ARENA",
                },
                {},
            )
            self.assertTrue(ok)
            game_el = parse_xml(start_raw).find("./response/game")
            gid = game_el.attrib["id"]
            self.assertTrue(gid.isdigit())
            self.assertGreater(int(gid), 0)

            ps_raw, ok = router.dispatch(
                "game_player.post_stats",
                {
                    "game_id": gid,
                    "stats[b_runs]": "5",
                    "stats[opp_b_runs]": "2",
                    "stats[b_hits]": "9",
                    "stats[opp_b_hits]": "6",
                    "stats[f_errors]": "0",
                    "stats[opp_f_errors]": "1",
                    "stats[innings_played]": "9",
                    "stats[win_p_name]": "Turner",
                    "stats[lose_p_name]": "Smith",
                },
                {},
            )
            self.assertTrue(ok)
            self.assertEqual(parse_xml(ps_raw).find("./response/game").attrib["wins"], "1")
            self.assertEqual(prof.stubs, 1250)

            fin_raw, ok = router.dispatch(
                "game_player.finish",
                {"game_id": gid, "player_id": "10001", "team_id": "10001"},
                {},
            )
            self.assertTrue(ok)
            # Must NOT double-count wins or stubs
            self.assertEqual(parse_xml(fin_raw).find("./response/game").attrib["wins"], "1")
            self.assertEqual(prof.stubs, 1250)
            self.assertEqual(prof.data["wins"], 1)
            self.assertEqual(prof.data["losses"], 0)

            # Summary, details, and extra_innings return expected XML structures
            sum_root = parse_xml(router.dispatch("arena_game.summary", {"id": gid}, {})[0])
            ags = sum_root.find("./response/arena_game_summary")
            self.assertIsNotNone(ags)
            for tag in ("home_team", "away_team", "linescore", "winning_pitcher", "losing_pitcher", "potg"):
                self.assertIsNotNone(ags.find(f"./{tag}"))
            ls = ags.find("./linescore")
            self.assertEqual(ls.attrib["home_runs"], "5")
            self.assertEqual(ls.attrib["away_runs"], "2")

            det_root = parse_xml(router.dispatch("arena_game.details", {"id": gid}, {})[0])
            agd = det_root.find("./response/arena_game_details")
            self.assertIsNotNone(agd)
            self.assertEqual(agd.find("./home_team").attrib["id"], "10001")
            self.assertEqual(agd.find("./away_team").attrib["id"], "20001")

            ei_root = parse_xml(router.dispatch("arena_game.extra_innings", {}, {})[0])
            self.assertIsNotNone(ei_root.find("./response/extra_innings"))

    def test_vscpu_view_by_team_returns_real_mlb_team_and_stats(self):
        zip_path = Path(__file__).resolve().parent / "content" / "live_roster.zip"
        rosters = RosterStore(zip_path.parent) if zip_path.is_file() else RosterStore()
        team_stats_attrs = (
            "username", "tier",
            "team_avg", "team_home_runs_per_9", "team_runs_per_9", "team_stolen_bases_per_9",
            "team_era", "team_strikeouts_per_9", "team_runs_against_per_9", "team_home_runs_against_per_9",
        )
        with tempfile.TemporaryDirectory() as tmp:
            prof = LocalProfile.from_name(tmp, "mlb_cpu_test", online_id="LocalOwner")
            prof.data["team"]["created"] = True
            prof.data["team"]["name"] = "My Custom Team"
            prof.data["team"]["location"] = "Brazil"
            prof.save()
            router = Router(prof, rosters, 10215)

            for tid, expected_loc, expected_name, expected_abbr in (
                (0, "Baltimore", "Orioles", "BAL"),
                (1, "Boston", "Red Sox", "BOS"),
            ):
                raw, ok = router.dispatch("arena_team.view_by_team", {"team_id": str(tid)}, {})
                self.assertTrue(ok)
                root = parse_xml(raw)
                at = root.find("./response/arena_team")
                self.assertIsNotNone(at)
                self.assertEqual(at.attrib["id"], str(tid))
                self.assertEqual(at.attrib["location"], expected_loc)
                self.assertEqual(at.attrib["name"], expected_name)
                self.assertEqual(at.attrib["abbreviation"], expected_abbr)
                self.assertEqual(at.attrib["username"], "MLB CPU")
                self.assertEqual(at.attrib["tier"], "AL East")
                self.assertNotEqual(at.attrib["name"], "My Custom Team")
                for attr in team_stats_attrs:
                    self.assertIn(attr, at.attrib)
                    self.assertTrue(str(at.attrib[attr]).strip(), f"empty {attr}")
                _assert_valid_arena_players(self, root.find("./response/arena_players"), expected_total=25)

            # User's own arena_team.view also includes all TeamStats attributes
            my_root = parse_xml(router.dispatch("arena_team.view", {"player_id": "10001"}, {})[0])
            my_at = my_root.find("./response/arena_team")
            for attr in team_stats_attrs:
                self.assertIn(attr, my_at.attrib)
                self.assertTrue(str(my_at.attrib[attr]).strip(), f"empty {attr}")

    def test_arena_teams_data_mlb_cpu_http(self):
        team_stats_attrs = (
            "username", "tier",
            "team_avg", "team_home_runs_per_9", "team_runs_per_9", "team_stolen_bases_per_9",
            "team_era", "team_strikeouts_per_9", "team_runs_against_per_9", "team_home_runs_against_per_9",
        )
        with tempfile.TemporaryDirectory() as tmp:
            httpd, state = create_server(
                port=0,
                fls_port=0,
                profile_dir=Path(tmp) / "profiles",
                profile_name="mlb_teamxml_http",
                online_id="MlbXmlUser",
            )
            port = httpd.server_address[1]
            t = threading.Thread(target=httpd.serve_forever, daemon=True)
            t.start()
            try:
                base = f"http://127.0.0.1:{port}"
                with urllib.request.urlopen(f"{base}/arena_teams_data/1/team.xml", timeout=5) as resp:
                    self.assertEqual(resp.status, 200)
                    at = parse_xml(resp.read()).find("./response/arena_team")
                    self.assertIsNotNone(at)
                    self.assertEqual(at.attrib["id"], "1")
                    self.assertEqual(at.attrib["name"], "Red Sox")
                    for attr in team_stats_attrs:
                        self.assertIn(attr, at.attrib)
                        self.assertTrue(str(at.attrib[attr]).strip())

                with urllib.request.urlopen(f"{base}/arena_teams_data/10001/team.xml", timeout=5) as resp:
                    self.assertEqual(resp.status, 200)
                    at = parse_xml(resp.read()).find("./response/arena_team")
                    self.assertIsNotNone(at)
                    self.assertEqual(at.attrib["id"], "10001")
                    self.assertEqual(at.attrib["username"], "MlbXmlUser")
                    for attr in team_stats_attrs:
                        self.assertIn(attr, at.attrib)
                        self.assertTrue(str(at.attrib[attr]).strip())

                self.assertEqual(state.unhandled_routes, [])
            finally:
                httpd.fls_server.shutdown()
                httpd.shutdown()
                httpd.server_close()

    def test_quit_zero_zero_not_win_and_team_stats_accumulate(self):
        with tempfile.TemporaryDirectory() as tmp:
            prof = LocalProfile.from_name(tmp, "quit_stats", stubs=1000)
            prof.data["team"]["created"] = True
            prof.save()
            router = Router(prof, RosterStore(), 10215)

            # Game 1: quit at 0-0 (is_complete=false) -> loss, NOT win
            g1_raw, _ = router.dispatch(
                "game_player.create_game_and_join_server",
                {
                    "game[host_player_id]": "10001",
                    "game[host_team_id]": "10001",
                    "game[remote_player_id]": "0",
                    "game[remote_team_id]": "0",
                    "game[game_type]": "ARENA",
                },
                {},
            )
            gid1 = parse_xml(g1_raw).find("./response/game").attrib["id"]
            ps1_raw, _ = router.dispatch(
                "game_player.post_stats",
                {
                    "game_id": gid1,
                    "stats[b_runs]": "0",
                    "stats[opp_b_runs]": "0",
                    "stats[is_complete]": "false",
                    "stats[innings_played]": "1",
                },
                {},
            )
            g1_res = parse_xml(ps1_raw).find("./response/game")
            self.assertEqual(g1_res.attrib["wins"], "0")
            self.assertEqual(g1_res.attrib["losses"], "1")

            # Game 1 summary resolves MLB team 0 (Baltimore Orioles), NOT XI fallback 20001
            sum1 = parse_xml(router.dispatch("arena_game.summary", {"id": gid1}, {})[0])
            self.assertEqual(sum1.find("./response/arena_game_summary/away_team").attrib["id"], "0")
            self.assertEqual(sum1.find("./response/arena_game_summary/away_team").attrib["name"], "Orioles")

            # Game 2: complete win with batting & pitching stats updates team_avg & team_era
            g2_raw, _ = router.dispatch(
                "game_player.create_game_and_join_server",
                {
                    "game[host_player_id]": "10001",
                    "game[host_team_id]": "10001",
                    "game[remote_player_id]": "0",
                    "game[remote_team_id]": "1",
                    "game[game_type]": "ARENA",
                },
                {},
            )
            gid2 = parse_xml(g2_raw).find("./response/game").attrib["id"]
            router.dispatch(
                "game_player.post_stats",
                {
                    "game_id": gid2,
                    "stats[is_complete]": "true",
                    "stats[b_at_bats]": "32",
                    "stats[b_hits]": "10",
                    "stats[b_runs]": "6",
                    "stats[b_hr]": "2",
                    "stats[b_stolen_bases]": "1",
                    "stats[innings_played]": "9",
                    "stats[p_earned_runs]": "2",
                    "stats[p_innings_pitched]": "9",
                    "stats[p_k]": "11",
                    "stats[p_runs_given_up]": "3",
                    "stats[opp_b_runs]": "3",
                    "stats[opp_b_hr]": "1",
                },
                {},
            )
            router.dispatch(
                "arena_player.update_stats",
                {"game_id": gid2, "home_team": "10001", "away_team": "1", "cpu_team": "1", "skill_level": "All-Star"},
                {},
            )
            self.assertEqual(prof.data["wins"], 1)
            self.assertEqual(prof.data["losses"], 1)
            my_at = parse_xml(router.dispatch("arena_team.view", {"player_id": "10001"}, {})[0]).find("./response/arena_team")
            self.assertEqual(my_at.attrib["team_avg"], ".312")
            self.assertEqual(my_at.attrib["team_era"], "2.00")
            self.assertEqual(my_at.attrib["team_strikeouts_per_9"], "11.00")
            self.assertEqual(my_at.attrib["team_home_runs_against_per_9"], "1.00")

    def test_postgame_create_picks_10_cards_and_saves_exact_winner(self):
        zip_path = Path(__file__).resolve().parent / "content" / "live_roster.zip"
        rosters = RosterStore(zip_path.parent) if zip_path.is_file() else RosterStore()
        with tempfile.TemporaryDirectory() as tmp:
            prof = LocalProfile.from_name(tmp, "picks_exact", online_id="PickerUser", roster_players=rosters.players if hasattr(rosters, "players") else None)
            router = Router(prof, rosters, 10215)
            raw, ok = router.dispatch("arena_player.create_picks", {"game_id": "100003"}, {})
            self.assertTrue(ok)
            root = parse_xml(raw)
            ac_el = root.find("./response/arena_cards")
            self.assertEqual(ac_el.attrib["count"], "10")
            cards = ac_el.findall("./arena_card")
            self.assertEqual(len(cards), 10)
            fr = root.find("./response/final_result")
            res_idx = int(fr.attrib["result"])
            last_idx = int(fr.attrib["last"])
            self.assertTrue(0 <= res_idx <= 9)
            self.assertTrue(0 <= last_idx <= 9)
            self.assertNotEqual(res_idx, last_idx)

            winner_id = cards[res_idx].attrib["id"]
            self.assertIn(winner_id, prof.data["inventory"])
            winner = prof.data["inventory"][winner_id]

            inv_root = parse_xml(router.dispatch("inventory.view", {}, {})[0])
            inv_ids = [el.attrib["id"] for el in inv_root.findall("./response/items/item")]
            self.assertIn(winner_id, inv_ids)

            pos = str(winner.get("role") or winner.get("position") or "SP").strip().upper()
            if winner.get("is_pitcher"):
                tab = pos if pos in ("SP", "RP", "CP") else "RP"
            else:
                tab = pos if pos in ("C", "1B", "2B", "3B", "SS", "LF", "CF", "RF") else "1B"
            sq_root = parse_xml(router.dispatch("arena_squad.view_inventory", {"filter_pos_name": tab}, {})[0])
            sq_ids = [el.attrib["id"] for el in sq_root.findall("./response/arena_cards/arena_card")]
            self.assertIn(winner_id, sq_ids)

    def test_postgame_summary_uses_update_stats_teams_and_rating_init(self):
        with tempfile.TemporaryDirectory() as tmp:
            prof = LocalProfile.from_name(tmp, "summary_fix", online_id="PS3Player", stubs=5000)
            prof.data["team"]["created"] = True
            prof.data["team"]["name"] = "Brazil Holys"
            prof.data["team"]["location"] = "Brazil"
            prof.save()
            router = Router(prof, RosterStore(), 10215)

            # Simulate exact Play vs CPU mid-game exit sequence where create_game sends slot indices (1, 0)
            g_raw, _ = router.dispatch(
                "game_player.create_game_and_join_server",
                {
                    "game[host_player_id]": "10001",
                    "game[host_team_id]": "1",
                    "game[remote_player_id]": "0",
                    "game[remote_team_id]": "0",
                    "game[game_type]": "ARENA",
                },
                {},
            )
            gid = parse_xml(g_raw).find("./response/game").attrib["id"]
            router.dispatch(
                "game_player.post_stats",
                {
                    "game_id": gid,
                    "stats[b_runs]": "0",
                    "stats[opp_b_runs]": "0",
                    "stats[is_complete]": "false",
                    "stats[innings_played]": "1",
                },
                {},
            )
            router.dispatch(
                "arena_player.update_stats",
                {
                    "game_id": gid,
                    "home_team": "10001",
                    "away_team": "1",
                    "cpu_team": "1",
                    "home_won": "false",
                    "inning": "1",
                    "skill_level": "1",
                },
                {},
            )
            sum_root = parse_xml(router.dispatch("arena_game.summary", {"id": gid}, {})[0])
            ags = sum_root.find("./response/arena_game_summary")
            home_el = ags.find("./home_team")
            away_el = ags.find("./away_team")
            self.assertEqual(home_el.attrib["id"], "10001")
            self.assertEqual(home_el.attrib["name"], "Brazil Holys")
            self.assertEqual(home_el.attrib["rating_init"], "1500")
            self.assertEqual(home_el.attrib["rating_end"], "1500")
            self.assertEqual(home_el.attrib["rating_change"], "0")
            self.assertEqual(away_el.attrib["id"], "1")
            self.assertEqual(away_el.attrib["name"], "Red Sox")
            self.assertEqual(away_el.attrib["location"], "Boston")
            self.assertEqual(away_el.attrib["rating_init"], "1555")
            self.assertEqual(away_el.attrib["rating_end"], "1555")
            self.assertEqual(away_el.attrib["rating_change"], "0")
            self.assertEqual(ags.attrib["winning_team"], "Red Sox")
            for tag in ("winning_pitcher", "losing_pitcher", "potg"):
                el = ags.find(f"./{tag}")
                for k in ("stat1_name", "stat1_val", "stat2_name", "stat2_val", "stat3_name", "stat3_val", "stat4_name", "stat4_val"):
                    self.assertIn(k, el.attrib)

            det_root = parse_xml(router.dispatch("arena_game.details", {"id": gid}, {})[0])
            self.assertEqual(det_root.find("./response/arena_game_details/home_team").attrib["id"], "10001")
            self.assertEqual(det_root.find("./response/arena_game_details/away_team").attrib["id"], "1")


class DiamondDynastyAuditFixTests(unittest.TestCase):
    def test_rosters_full_attributes_and_pitch_repertoire(self):
        zip_path = Path(__file__).resolve().parent / "content" / "live_roster.zip"
        if not zip_path.is_file():
            self.skipTest("server/content/live_roster.zip not present")
        players = load_roster_players(zip_path)
        by_name = {(p["first_name"], p["last_name"]): p for p in players}
        kershaw = by_name[("Clayton", "Kershaw")]
        self.assertGreater(kershaw["stamina"], 75)
        self.assertGreater(kershaw["hits_per_bf"], 70)
        self.assertGreater(kershaw["k_per_bf"], 70)
        self.assertGreater(len(kershaw.get("pitch_types", [])), 2)
        trout = by_name[("Mike", "Trout")]
        self.assertGreater(trout["contact_right"], 70)
        self.assertGreater(trout["power_right"], 70)
        self.assertGreater(trout["speed"], 70)
        self.assertGreater(trout["fielding_ability"], 65)
        molina = by_name[("Yadier", "Molina")]
        self.assertGreater(molina["blocking"], 70)
        self.assertEqual(len(kershaw["plr_att_20"]), 20)
        self.assertEqual(len(kershaw["pitch_types_6"]), 6)
        self.assertEqual(len(kershaw["pitcher_atts_24"]), 24)
        self.assertEqual(len(trout["plr_att_20"]), 20)
        self.assertEqual(trout["pitch_types_6"], [255] * 6)
        self.assertEqual(trout["pitcher_atts_24"], [0] * 24)

    def test_arena_players_attribute_names_roles_and_pitch_types(self):
        zip_path = Path(__file__).resolve().parent / "content" / "live_roster.zip"
        roster = load_roster_players(zip_path) if zip_path.is_file() else None
        with tempfile.TemporaryDirectory() as tmp:
            prof = LocalProfile.from_name(tmp, "ap_schema", roster_players=roster)
            prof.data["team"]["created"] = True
            prof.save()
            router = Router(prof, RosterStore(), 10215)
            root = parse_xml(router.dispatch("arena_team.view", {}, {})[0])
            ap = root.find("./response/arena_players")
            self.assertIsNotNone(ap)
            attr_names = ap.attrib.get("attribute_names", "")
            self.assertTrue(attr_names)
            names = attr_names.split("|")
            self.assertEqual(names, list(ARENA_ATTRIBUTE_NAMES))
            self.assertEqual(ap.attrib.get("stat_names"), "energy")
            players = ap.findall("./arena_player")
            self.assertGreaterEqual(len(players), 25)
            for p in players:
                self.assertEqual(p.attrib.get("player_stats"), "100")
                p_attrs = p.attrib["player_attributes"].split("|")
                self.assertEqual(len(p_attrs), len(ARENA_ATTRIBUTE_NAMES))
                self.assertEqual(len(p_attrs[4].split(",")), 20)
                self.assertEqual(len(p_attrs[5].split(",")), 6)
                self.assertEqual(len(p_attrs[6].split(",")), 24)
                if p.attrib["is_active"] == "true" and int(p.attrib["position"]) == 0:
                    pr = int(p.attrib["pitching_role"])
                    role = int(p.attrib["role"])
                    if pr == 1:
                        self.assertEqual(role, 0)
                    elif pr == 2:
                        self.assertEqual(role, 2)
                    elif pr in (3, 4, 5):
                        self.assertEqual(role, 1)
                    if roster:
                        self.assertIn("pitch_type_1", p.attrib)

    def test_hsv_ps3_byte_scale_and_legacy_migration(self):
        dt = default_team()
        self.assertEqual(
            (dt["primary_hue"], dt["primary_saturation"], dt["primary_brightness"]),
            _hsv_to_ps3(210, 80, 65),
        )
        self.assertEqual((dt["primary_hue"], dt["primary_saturation"], dt["primary_brightness"]), (149, 204, 166))
        # CPU & XI XML also use 0..255 byte HSV
        cpu_el = ET.fromstring(mlb_cpu_team_xml(1))
        self.assertTrue(0 <= int(cpu_el.attrib["primary_hue"]) <= 255)
        self.assertTrue(0 <= int(cpu_el.attrib["secondary_brightness"]) <= 255)
        from dd import XI_CPU_TEAMS
        xi_el = ET.fromstring(xi_team_xml(XI_CPU_TEAMS[0]))
        self.assertTrue(0 <= int(xi_el.attrib["primary_hue"]) <= 255)
        # Legacy exact defaults migrate on load
        with tempfile.TemporaryDirectory() as tmp:
            prof_path = Path(tmp) / "legacy_hsv.json"
            prof = LocalProfile.from_name(tmp, "legacy_hsv")
            prof.data["team"].update({
                "primary_hue": 210, "primary_saturation": 80, "primary_brightness": 65,
                "secondary_hue": 0, "secondary_saturation": 0, "secondary_brightness": 95,
                "tertiary_hue": 35, "tertiary_saturation": 90, "tertiary_brightness": 85,
            })
            prof.save()
            self.assertTrue(prof_path.is_file())
            reloaded = LocalProfile.from_name(tmp, "legacy_hsv")
            rt = reloaded.data["team"]
            self.assertEqual((rt["primary_hue"], rt["primary_saturation"], rt["primary_brightness"]), _hsv_to_ps3(210, 80, 65))
            self.assertEqual((rt["secondary_hue"], rt["secondary_saturation"], rt["secondary_brightness"]), _hsv_to_ps3(0, 0, 95))
            self.assertEqual((rt["tertiary_hue"], rt["tertiary_saturation"], rt["tertiary_brightness"]), _hsv_to_ps3(35, 90, 85))

    def test_uniform_strings_not_truncated_at_64_chars(self):
        jersey = "149,204,166,0,0,242,0,149,204,166,0,0,0,242,25,230,217,0,0,0,242,25,230,217,149,204,166,0,0,242,25,230,217,"
        sockshoes = "149,204,166,0,0,0,242,25,230,217,149,204,166,0,0,242,0,149,204,166,25,230,217,0,0,242,149,204,166,"
        fav_colors = "".join(f"{(i * 7) % 256},{(i * 11) % 256},{(i * 13) % 256}," for i in range(34))
        self.assertGreater(len(jersey), 100)
        self.assertGreater(len(sockshoes), 90)
        self.assertGreater(len(fav_colors), 300)
        with tempfile.TemporaryDirectory() as tmp:
            prof = LocalProfile.from_name(tmp, "uni_len")
            prof.data["team"]["created"] = True
            prof.save()
            router = Router(prof, RosterStore(), 10215)
            router.dispatch(
                "arena_team.upload_creation",
                {
                    "uniform_jersey_home": jersey,
                    "uniform_sockshoes_home": sockshoes,
                    "uniform_favorite_colors": fav_colors,
                },
                {},
            )
            reloaded = LocalProfile.from_name(tmp, "uni_len")
            u = reloaded.data["team"]["uniform"]
            self.assertEqual(u["uniform_jersey_home"], jersey)
            self.assertEqual(u["uniform_sockshoes_home"], sockshoes)
            self.assertEqual(u["uniform_favorite_colors"], fav_colors)
            root = parse_xml(Router(reloaded, RosterStore(), 10215).dispatch("arena_team.view", {}, {})[0])
            at = root.find("./response/arena_team")
            self.assertEqual(at.attrib["uniform_jersey_home"], jersey)
            self.assertEqual(at.attrib["uniform_sockshoes_home"], sockshoes)
            self.assertEqual(at.attrib["uniform_favorite_colors"], fav_colors)

    def test_dd_home_rating_player_card_and_pack_reveal_bars(self):
        zip_path = Path(__file__).resolve().parent / "content" / "live_roster.zip"
        roster = load_roster_players(zip_path) if zip_path.is_file() else None
        with tempfile.TemporaryDirectory() as tmp:
            rosters = RosterStore(Path(__file__).resolve().parent / "content") if zip_path.is_file() else RosterStore()
            prof = LocalProfile.from_name(tmp, "ui_fix", roster_players=roster, stubs=5000)
            prof.data["team"]["created"] = True
            prof.save()
            router = Router(prof, rosters, 10215)

            # DD Home panels include rating / elo / tier / division
            hp = parse_xml(router.dispatch("arena_home.panels", {}, {})[0]).find("./response")
            at = hp.find("./arena_team")
            self.assertEqual(int(at.attrib["rating"]), 1500)
            self.assertEqual(int(at.attrib["elo"]), 1500)
            self.assertTrue(at.attrib["tier"])
            self.assertEqual(at.attrib["division"], at.attrib["tier"])
            self.assertEqual(int(hp.find("./panels").attrib["rating"]), 1500)
            prog = hp.find("./progress")
            self.assertIsNotNone(prog)
            self.assertEqual(int(prog.attrib["rating_current"]), 1500)
            self.assertEqual(prog.attrib["division_tex"], "achievement_ds")
            self.assertEqual(prog.attrib["division_min_tex"], "achievement_ss")
            self.assertEqual(prog.attrib["division_max_tex"], "achievement_cs")

            # Player card lookup by roster_player_id (owned) via arena_team.view_player (func_0072ECC8 expects <arena_player attribute_names=...>)
            owned_id = str(prof.data["squad"]["lineup"][0])
            owned_card = prof.data["inventory"][owned_id]
            rid = int(owned_card.get("roster_player_id", owned_id))
            pc_resp = parse_xml(router.dispatch("arena_team.view_player", {"roster_player_id": str(rid)}, {})[0]).find("./response")
            pc = pc_resp.find("./arena_player")
            self.assertIsNotNone(pc)
            self.assertGreater(int(pc.attrib["ovr"]), 0)
            self.assertEqual(pc.attrib["attribute_names"].split("|"), list(ARENA_ATTRIBUTE_NAMES))
            self.assertEqual(pc.attrib.get("stat_names"), "energy")
            self.assertEqual(pc.attrib.get("player_stats"), "100")
            pc_attrs = pc.attrib["player_attributes"].split("|")
            self.assertEqual(len(pc_attrs), 7)
            self.assertEqual(len(pc_attrs[4].split(",")), 20)
            self.assertEqual(len(pc_attrs[5].split(",")), 6)
            self.assertEqual(len(pc_attrs[6].split(",")), 24)

            # Player card lookup fallback via roster_players (unowned or any MLB player)
            if roster:
                sample = next(p for p in roster if str(p["id"]) not in prof.data["inventory"])
                vc_resp = parse_xml(router.dispatch("arena_player.view_card", {"roster_player_id": str(sample["roster_player_id"])}, {})[0]).find("./response")
                vc = vc_resp.find("./player")
                self.assertIsNotNone(vc)
                self.assertEqual(int(vc.attrib["ovr"]), int(sample["ovr"]))
                self.assertIsNotNone(vc_resp.find("./statbars/statpage/column/stat"))
                self.assertEqual(len(vc_resp.findall("./statgrid/statcol")), 7)
                self.assertEqual(len(vc_resp.findall("./statgrid/statcol")[0].findall("./stat")), 3)

                # Historical 2014 and career stats from STATS_PS3.BIN (batter & pitcher, plus owned enrichment)
                trout = next(p for p in roster if p["name"] == "Mike Trout")
                t_resp = parse_xml(router.dispatch("arena_player.view_card", {"roster_player_id": str(trout["roster_player_id"])}, {})[0]).find("./response")
                t_cols = t_resp.findall("./statgrid/statcol")
                self.assertEqual(len(t_cols), 7)
                t_avg_stats = {s.attrib["name"]: s.attrib["value"] for s in t_cols[0].findall("./stat")}
                self.assertEqual(t_avg_stats["2014 AVG"], ".287")
                self.assertEqual(t_avg_stats["CAR AVG"], ".305")
                t_hr_stats = {s.attrib["name"]: s.attrib["value"] for s in t_cols[1].findall("./stat")}
                self.assertEqual(t_hr_stats["2014 HR"], "36")
                self.assertEqual(t_hr_stats["CAR HR"], "98")

                kershaw = next(p for p in roster if p["name"] == "Clayton Kershaw")
                k_resp = parse_xml(router.dispatch("arena_player.view_card", {"roster_player_id": str(kershaw["roster_player_id"])}, {})[0]).find("./response")
                k_cols = k_resp.findall("./statgrid/statcol")
                self.assertEqual(len(k_cols), 7)
                k_era_stats = {s.attrib["name"]: s.attrib["value"] for s in k_cols[2].findall("./stat")}
                self.assertEqual(k_era_stats["2014 ERA"], "1.77")
                self.assertEqual(k_era_stats["CAR ERA"], "2.48")

                # Owned inventory card lacking pre-saved historical dicts should still enrich from roster
                stale_owned = dict(trout)
                stale_owned.pop("season_2014", None)
                stale_owned.pop("career_stats", None)
                prof.data["inventory"][str(trout["id"])] = stale_owned
                to_resp = parse_xml(router.dispatch("arena_player.view_card", {"id": str(trout["id"])}, {})[0]).find("./response")
                to_cols = to_resp.findall("./statgrid/statcol")
                self.assertEqual({s.attrib["name"]: s.attrib["value"] for s in to_cols[0].findall("./stat")}["2014 AVG"], ".287")

            # Pack open populates 5 stat bars (both legacy & 0-indexed attribute_0..4) & no raw list strings on <item>
            opened_before = int(prof.data.get("packs_opened", 0))
            open_root = parse_xml(router.dispatch("inventory.open_pack", {"item_id": "10081"}, {})[0])
            items = open_root.findall("./response/items/item")
            self.assertEqual(len(items), 8 if zip_path.is_file() else 6)
            mlb_items = [it for it in items if int(it.attrib.get("type_id", 0)) == 0]
            self.assertGreaterEqual(len(mlb_items), 1)
            for it in mlb_items:
                for idx in range(1, 6):
                    self.assertTrue(it.attrib.get(f"stat_{idx}_name"))
                    self.assertGreaterEqual(int(it.attrib.get(f"bar_{idx}", -1)), 0)
                    self.assertTrue(it.attrib.get(f"attribute_{idx - 1}_name"))
                    self.assertGreaterEqual(int(it.attrib.get(f"attribute_{idx - 1}_value", -1)), 0)
                for k, v in it.attrib.items():
                    self.assertFalse(v.startswith("[") and v.endswith("]"), f"raw list serialized in {k}={v}")
            self.assertEqual(int(prof.data.get("packs_opened", 0)), opened_before + 1)

    def test_marketplace_full_lifecycle(self):
        zip_path = Path(__file__).resolve().parent / "content" / "live_roster.zip"
        rosters = RosterStore(Path(__file__).resolve().parent / "content") if zip_path.is_file() else RosterStore()
        roster = rosters.load_players() if zip_path.is_file() else None
        with tempfile.TemporaryDirectory() as tmp:
            prof = LocalProfile.from_name(tmp, "market_test", roster_players=roster, stubs=50000)
            router = Router(prof, rosters, 10215)

            # View, filter, paginate
            mv = parse_xml(router.dispatch("marketplace.view", {"page": "1", "main_filter": "MLB_PLAYER"}, {})[0]).find("./response")
            items_el = mv.find("./items")
            self.assertIsNotNone(items_el)
            first_items = items_el.findall("./item")
            self.assertGreater(len(first_items), 0)
            self.assertTrue(first_items[0].attrib.get("market_name"))
            self.assertTrue(first_items[0].attrib.get("attribute_0_name"))
            self.assertIn("roster_player_id", first_items[0].attrib)
            self.assertIn("original_team_id", first_items[0].attrib)
            self.assertIn("actionshot_handle", first_items[0].attrib)
            if roster:
                self.assertTrue(first_items[0].attrib["actionshot_handle"])
            self.assertIn("has_actionshot", first_items[0].attrib)
            self.assertIn(first_items[0].attrib["in_squad"], ("0", "1"))
            self.assertIsNotNone(mv.find("./dynamic_filters"))
            self.assertIsNotNone(mv.find("./main_filter"))

            # Rarity filter passed via main_filter (as sent by EBOOT func_00246C2C) and dynamic_filter
            mv_gold = parse_xml(router.dispatch("marketplace.view", {"page": "1", "main_filter": "GOLD"}, {})[0]).findall("./response/items/item")
            self.assertGreater(len(mv_gold), 0)
            for item in mv_gold:
                self.assertEqual(item.attrib["rarity_id"], "3")
            mv_diamond = parse_xml(router.dispatch("marketplace.view", {"page": "1", "main_filter": "DIAMOND"}, {})[0]).findall("./response/items/item")
            if roster:
                self.assertGreater(len(mv_diamond), 0)
            for item in mv_diamond:
                self.assertEqual(item.attrib["rarity_id"], "4")
            mv_silver = parse_xml(router.dispatch("marketplace.view", {"page": "1", "main_filter": "SILVER"}, {})[0]).findall("./response/items/item")
            self.assertGreater(len(mv_silver), 0)
            for item in mv_silver:
                self.assertEqual(item.attrib["rarity_id"], "2")
            mv_dyn_gold = parse_xml(router.dispatch("marketplace.view", {"page": "1", "main_filter": "MLB_PLAYER", "dynamic_filter": "GOLD"}, {})[0]).findall("./response/items/item")
            self.assertGreater(len(mv_dyn_gold), 0)
            for item in mv_dyn_gold:
                self.assertEqual(item.attrib["rarity_id"], "3")

            # item_ref_id filters directly to that player card
            ref_target_id = first_items[0].attrib["id"]
            mv_ref = parse_xml(router.dispatch("marketplace.view", {"item_ref_id": ref_target_id}, {})[0]).findall("./response/items/item")
            self.assertEqual([i.attrib["id"] for i in mv_ref], [ref_target_id])
            # Choose an affordable player from the catalog
            target = min(first_items, key=lambda e: int(e.attrib["buy_now"]))
            if int(target.attrib["buy_now"]) > 40000:
                last_page = items_el.attrib["total_pages"]
                mv2 = parse_xml(router.dispatch("marketplace.view", {"page": last_page, "main_filter": "MLB_PLAYER"}, {})[0]).find("./response")
                target = mv2.findall("./items/item")[0]
            lid = target.attrib["id"]
            buy_now = int(target.attrib["buy_now"])
            sell_now = int(target.attrib["sell_now"])

            # View listing includes sales_tax=10 & display_price / display_quantity
            ml = parse_xml(router.dispatch("marketplace.view_listing", {"listing_id": lid}, {})[0]).find("./response")
            s_items = ml.findall("./items_to_sell/item")
            b_items = ml.findall("./items_to_buy/item")
            self.assertEqual(len(s_items), 2)
            self.assertEqual(len(b_items), 2)
            self.assertEqual(s_items[0].attrib["display_price"], str(buy_now))
            self.assertEqual(s_items[0].attrib["display_quantity"], "1")
            self.assertEqual(ml.find("./marketplace").attrib["sales_tax"], "10")

            # BUYINSTANT
            stubs_before = prof.stubs
            bi = parse_xml(router.dispatch("marketplace.submit_order", {
                "listing_id": lid, "is_instant": "true", "is_sell": "false", "price": str(buy_now), "quantity": "1",
            }, {})[0]).find("./response/order")
            self.assertGreater(int(bi.attrib["id"]), 0)
            self.assertEqual(prof.stubs, stubs_before - buy_now)
            self.assertIn(lid, prof.data["inventory"])

            # SELLINSTANT (10% tax)
            stubs_after_buy = prof.stubs
            expected_payout = max(1, int(round(sell_now * 0.90)))
            si = parse_xml(router.dispatch("marketplace.submit_order", {
                "listing_id": lid, "is_instant": "true", "is_sell": "true", "price": str(sell_now), "quantity": "1",
            }, {})[0]).find("./response/order")
            self.assertGreater(int(si.attrib["id"]), 0)
            self.assertEqual(prof.stubs, stubs_after_buy + expected_payout)

            # Custom BUY order + cancel refunds stubs
            stubs_before_order = prof.stubs
            bo = parse_xml(router.dispatch("marketplace.submit_order", {
                "listing_id": lid, "is_instant": "false", "is_sell": "false", "price": "123", "quantity": "1",
            }, {})[0]).find("./response/order")
            oid = bo.attrib["id"]
            self.assertEqual(prof.stubs, stubs_before_order - 123)
            my_orders = parse_xml(router.dispatch("marketplace.view_my_orders", {}, {})[0]).findall("./response/orders/order")
            self.assertEqual(len(my_orders), 1)
            self.assertEqual(my_orders[0].attrib["id"], oid)
            co = parse_xml(router.dispatch("marketplace.cancel_order", {"id": oid}, {})[0]).find("./response/order")
            self.assertEqual(co.attrib["status"], "cancelled")
            self.assertEqual(prof.stubs, stubs_before_order)

            # Completed orders clears has_newly_completed_orders flag
            self.assertTrue(prof.data.get("market_has_new_completed"))
            comp = parse_xml(router.dispatch("marketplace.view_completed_orders", {"page": "1"}, {})[0]).findall("./response/orders/order")
            self.assertGreaterEqual(len(comp), 2)
            self.assertFalse(prof.data.get("market_has_new_completed"))

    def test_collections_standings_achievements_history_and_summary(self):
        zip_path = Path(__file__).resolve().parent / "content" / "live_roster.zip"
        rosters = RosterStore(Path(__file__).resolve().parent / "content") if zip_path.is_file() else RosterStore()
        roster = rosters.load_players() if zip_path.is_file() else None
        with tempfile.TemporaryDirectory() as tmp:
            prof = LocalProfile.from_name(tmp, "records_test", roster_players=roster, stubs=1000)
            prof.data["team"]["created"] = True
            prof.data["games"].append({
                "id": 10, "game_type": "XI", "timestamp": "2026-01-01T00:00:00Z",
                "home_team": str(prof.player_id), "away_team": "1",
                "my_runs": 5, "opp_runs": 3, "my_hits": 9, "opp_hits": 6,
                "my_errors": 0, "opp_errors": 1, "innings": 10, "won": True,
            })
            prof.save()
            router = Router(prof, rosters, 10215)

            # Collections (gating + authentic BAL Legend reward)
            cc_calc = parse_xml(router.dispatch("arena_collection.calculate", {}, {})[0]).find("./response/collections")
            self.assertEqual(cc_calc.attrib["count"], "30")
            self.assertEqual(len(cc_calc.findall("./collection")), 30)
            cc = parse_xml(router.dispatch("arena_collection.view", {"filter_team_name": "BAL", "show_owned": "0"}, {})[0]).find("./response")
            sd = cc.find("./side_data")
            self.assertIsNotNone(sd)
            self.assertEqual(sd.attrib["has_reward"], "true")
            self.assertIn("progress_cur", sd.attrib)
            self.assertIn("progress_total", sd.attrib)
            self.assertEqual(
                sd.attrib.get("collection_progress_display"),
                f"{sd.attrib['progress_cur']}/{sd.attrib['progress_total']}",
            )
            reward_el = cc.find("./reward_card")
            self.assertIsNotNone(reward_el)
            if roster:
                self.assertEqual(reward_el.attrib["roster_player_id"], "3076")
                self.assertEqual(reward_el.attrib["i_am_legend"], "true")
                self.assertEqual(reward_el.attrib["rarity_id"], "5")
            self.assertIsNotNone(cc.find("./dynamic_filters"))

            # Reject premature claim before owning enough BAL cards
            bal_pool = [p for p in (roster or []) if int(p.get("mlb_team_id", p.get("team_id", -1))) == 0]
            if roster:
                prof.data["inventory"] = {}
                rm_early = parse_xml(router.dispatch("arena_collection.reward_me", {"filter_team_name": "BAL"}, {})[0]).find("./response/collections")
                self.assertEqual(rm_early.attrib["reward"], "0")
                self.assertEqual(prof.stubs, 1000)
                for p in bal_pool[:5]:
                    prof.data["inventory"][str(p["id"])] = {**dict(p), "quantity": 1}
                prof.save()
                cc_ready = parse_xml(router.dispatch("arena_collection.view", {"filter_team_name": "BAL", "show_owned": "0"}, {})[0]).find("./response/side_data")
                self.assertEqual(cc_ready.attrib["can_reward"], "true")

            rm1 = parse_xml(router.dispatch("arena_collection.reward_me", {"filter_team_name": "BAL"}, {})[0]).find("./response/collections")
            self.assertEqual(rm1.attrib["reward"], "1")
            self.assertEqual(prof.stubs, 1500)
            if roster:
                self.assertIn("3076", prof.data["inventory"])
            rm2 = parse_xml(router.dispatch("arena_collection.reward_me", {"filter_team_name": "BAL"}, {})[0]).find("./response/collections")
            self.assertEqual(rm2.attrib["reward"], "0")
            self.assertEqual(prof.stubs, 1500)

            # Standings
            st = parse_xml(router.dispatch("arena_team_stats.view", {"tier": "ALL", "sort_column": "rating", "sort_order": "desc", "page": "1"}, {})[0]).find("./response")
            lb = st.find("./leaderboard")
            self.assertEqual(lb.attrib["topstatd1"], "CON")
            self.assertEqual(lb.attrib["topstatv1"], "con")
            self.assertGreater(len(lb.findall("./player")), 0)
            self.assertIn("con", lb.find("./player").attrib)
            self.assertIn("hr", lb.find("./player").attrib)
            self.assertIn("sb", lb.find("./player").attrib)
            self.assertEqual(len(st.findall("./leaderboard_columns/column")), 7)
            self.assertEqual(st.find("./leaderboard_columns/column").attrib["display_name"], "TEAM")
            self.assertIsNotNone(st.find("./my_stats"))

            # Achievements & patches
            ach = parse_xml(router.dispatch("arena_achievements.view", {}, {})[0]).find("./response/arena_achievements")
            first_ach = ach.find("./achievement_catagory/achievement")
            self.assertIsNotNone(first_ach)
            self.assertTrue(first_ach.attrib.get("desc"))
            self.assertTrue(first_ach.attrib.get("details1"))
            self.assertEqual(first_ach.attrib.get("reward_type"), "STUBS")
            self.assertGreater(int(first_ach.attrib.get("reward_value", 0)), 0)
            pat = parse_xml(router.dispatch("arena_achievements.view_patches", {"player_id": str(prof.player_id)}, {})[0]).find("./response/patches")
            self.assertEqual(len(pat.findall("./patch")), 2)

            # Game history & Extra Innings & Summary linescore
            gh = parse_xml(router.dispatch("game_archive.history", {"game_type": "ALL", "page": "1"}, {})[0]).find("./response")
            g_el = gh.find("./games/game")
            self.assertIsNotNone(g_el)
            self.assertEqual(int(g_el.attrib["home_score"]), 5)
            self.assertEqual(int(g_el.attrib["away_score"]), 3)
            self.assertEqual(int(g_el.attrib["home_hits"]), 9)
            self.assertEqual(int(g_el.attrib["away_errors"]), 1)
            self.assertTrue(g_el.attrib.get("home_name"))
            self.assertTrue(g_el.attrib.get("away_name"))
            self.assertEqual(g_el.attrib["display_date"], "2026-01-01")
            self.assertEqual(sum(int(g_el.attrib[f"home_runs_{i}"]) for i in range(1, 10)), 5)
            self.assertEqual(sum(int(g_el.attrib[f"away_runs_{i}"]) for i in range(1, 10)), 3)

            xi = parse_xml(router.dispatch("arena_game.extra_innings", {}, {})[0]).find("./response/extra_innings")
            self.assertEqual(int(xi.attrib["count"]), 1)

            ags = parse_xml(router.dispatch("arena_game.summary", {"id": "10"}, {})[0]).find("./response/arena_game_summary")
            inns = ags.findall("./linescore/inning")
            self.assertEqual(len(inns), 10)
            self.assertEqual(sum(int(i.attrib["home"]) for i in inns), 5)
            self.assertEqual(sum(int(i.attrib["away"]) for i in inns), 3)

    def test_dynasty_player_and_inventory_pagination(self):
        with tempfile.TemporaryDirectory() as tmp:
            prof = LocalProfile.from_name(tmp, "dd_plr_test")
            router = Router(prof, RosterStore(), 10215)

            # Create Dynasty Player
            dp = parse_xml(router.dispatch("arena_player.create_dd_player", {
                "first_name": "Hero", "last_name": "Player", "age": "21", "jersey_number": "99",
            }, {})[0]).find("./response/arena_player")
            self.assertEqual(dp.attrib["first_name"], "Hero")
            self.assertEqual(dp.attrib["last_name"], "Player")
            self.assertEqual(dp.attrib["id"], "99001")

            # Feed cards & execute feed
            fc = parse_xml(router.dispatch("arena_player.feed_cards", {"page": "1"}, {})[0]).find("./response")
            self.assertIsNotNone(fc.find("./arena_cards"))
            self.assertIsNotNone(fc.find("./pages"))
            prof.data["inventory"]["88888"] = {"id": 88888, "roster_player_id": 88888, "first_name": "Fodder", "last_name": "Card", "position": "1B", "ovr": 65, "quantity": 1}
            prof.save()
            ovr_before = int(prof.data["dd_player"].get("ovr", 70))
            fd = parse_xml(router.dispatch("arena_player.feed", {"card_ids": "88888"}, {})[0]).find("./response/arena_player")
            self.assertGreaterEqual(int(fd.attrib["ovr"]), ovr_before)

            # Equip & unequip item (PS3 client sends 0-based slot 0..4; view_items returns 1-based item_id_1..5)
            eq = parse_xml(router.dispatch("arena_player.equip_item", {"slot": "0", "item_id": "2001"}, {})[0]).find("./response")
            self.assertEqual(eq.find("./items").attrib["item_id_1"], "2001")
            ueq = parse_xml(router.dispatch("arena_player.unequip_item", {"slot": "0"}, {})[0]).find("./response")
            self.assertEqual(ueq.find("./items").attrib["item_id_1"], "0")

            # Inventory unpaginated vs paginated & filtered + items.total_pages
            full = parse_xml(router.dispatch("inventory.view", {}, {})[0]).find("./response/items")
            total_all = len(full.findall("./item"))
            self.assertGreater(total_all, 10)
            paged = parse_xml(router.dispatch("inventory.view", {"page": "1", "per_page": "5"}, {})[0]).find("./response/items")
            self.assertEqual(len(paged.findall("./item")), 5)
            self.assertGreater(int(paged.attrib["total_pages"]), 1)
            packs_only = parse_xml(router.dispatch("inventory.view", {"type_id": "4"}, {})[0]).find("./response/items")
            self.assertTrue(all(it.attrib["type_id"] == "4" for it in packs_only.findall("./item")))
            tp = parse_xml(router.dispatch("items.total_pages", {"per_page": "5"}, {})[0]).find("./response/items")
            self.assertEqual(int(tp.attrib["total_pages"]), (total_all + 4) // 5)

    def test_dd_logo_default_form_upload_and_etag_caching(self):
        with tempfile.TemporaryDirectory() as tmp:
            httpd, _state = create_server(
                port=0,
                fls_port=0,
                profile_dir=tmp,
                profile_name="logo_e2e",
            )
            port = httpd.server_address[1]
            thread = threading.Thread(target=httpd.serve_forever, daemon=True)
            thread.start()
            try:
                base = f"http://127.0.0.1:{port}"

                # Before team creation, logo0.bin returns 404
                with self.assertRaises(urllib.error.HTTPError) as ctx:
                    urllib.request.urlopen(f"{base}/arena_teams_data/10001/logo0.bin", timeout=5)
                self.assertEqual(ctx.exception.code, 404)
                ctx.exception.close()

                # Create team without uploading a logo
                create_body = urllib.parse.urlencode({
                    "name": "Shield FC",
                    "location": "Rio",
                    "abbreviation": "SFC",
                    "primary_hue": "120",
                    "primary_saturation": "200",
                    "primary_brightness": "180",
                    "secondary_hue": "30",
                    "secondary_saturation": "210",
                    "secondary_brightness": "240",
                }).encode("utf-8")
                req = urllib.request.Request(
                    f"{base}/arena_teams/create.xml",
                    data=create_body,
                    headers={"Content-Type": "application/x-www-form-urlencoded"},
                    method="POST",
                )
                with urllib.request.urlopen(req, timeout=5) as resp:
                    self.assertEqual(resp.status, 200)
                    initial_logo_ver = int(parse_xml(resp.read()).find("./response/arena_team").attrib["logo_version"])

                # Default starter logo0.bin is served with unquoted 32-char hex MD5 ETag
                with urllib.request.urlopen(f"{base}/arena_teams_data/10001/logo0.bin", timeout=5) as resp:
                    self.assertEqual(resp.status, 200)
                    self.assertEqual(resp.headers.get("Content-Type"), "application/octet-stream")
                    default_bytes = resp.read()
                    default_etag = resp.headers.get("ETag")
                expected_etag = hashlib.md5(default_bytes).hexdigest()
                self.assertEqual(default_etag, expected_etag)
                self.assertEqual(len(default_etag), 32)
                self.assertNotIn('"', default_etag)

                raw_logo = zlib.decompress(default_bytes)
                self.assertEqual(len(raw_logo), 36084)
                hdr_vals = struct.unpack_from(">IIIIIIIII", raw_logo, 0)
                self.assertEqual(hdr_vals[:4], (0x54, 0x18, 0x3E8, 0x1F4))
                self.assertEqual(hdr_vals[7], 3)  # num_layers == 3
                layer0_scale_x, layer0_scale_y = struct.unpack_from(">hh", raw_logo, 0x54 + 6)
                self.assertEqual((layer0_scale_x, layer0_scale_y), (0x4800, 0x4800))

                # Default logo is served for Main + Home/Away Jersey & Cap/Scoreboard slots (0, 1, 2, 5, 6),
                # while unused slots (3, 4, 7, 8) remain 404.
                for s in ("1", "2", "5", "6"):
                    with urllib.request.urlopen(f"{base}/arena_teams_data/10001/logo{s}.bin", timeout=5) as resp:
                        self.assertEqual(resp.status, 200)
                        s_bytes = resp.read()
                        s_etag = resp.headers.get("ETag")
                    self.assertEqual(s_etag, hashlib.md5(s_bytes).hexdigest())
                    self.assertEqual(len(zlib.decompress(s_bytes)), 36084)
                for s in ("3", "4", "7", "8"):
                    with self.assertRaises(urllib.error.HTTPError) as ctx404:
                        urllib.request.urlopen(f"{base}/arena_teams_data/10001/logo{s}.bin", timeout=5)
                    self.assertEqual(ctx404.exception.code, 404)
                    ctx404.exception.close()

                # If-None-Match matching ETag returns 304 Not Modified with same ETag
                cond_req = urllib.request.Request(
                    f"{base}/arena_teams_data/10001/logo0.bin",
                    headers={"If-None-Match": default_etag},
                    method="GET",
                )
                with self.assertRaises(urllib.error.HTTPError) as ctx304:
                    urllib.request.urlopen(cond_req, timeout=5)
                self.assertEqual(ctx304.exception.code, 304)
                self.assertEqual(ctx304.exception.headers.get("ETag"), default_etag)
                ctx304.exception.close()

                # Upload MAIN LOGO via x-www-form-urlencoded with unescaped '+' in base64 data
                payload_main = b"\x00\x3f\xff\xfb\xef\xbe" + zlib.compress(b"\xfe\xff" * 400 + b"MAIN_LOGO")
                b64_main = base64.b64encode(payload_main).decode("ascii")
                self.assertIn("+", b64_main)
                up_body = (
                    f"arena_team_id=10001&creation_type=MAIN+LOGO"
                    f"&uniform_favorite_colors=1,2,3,"
                    f"&data={b64_main}&image={base64.b64encode(b'PREV').decode('ascii')}"
                ).encode("ascii")
                up_req = urllib.request.Request(
                    f"{base}/arena_teams/upload_creation.xml",
                    data=up_body,
                    headers={"Content-Type": "application/x-www-form-urlencoded"},
                    method="POST",
                )
                with urllib.request.urlopen(up_req, timeout=5) as resp:
                    self.assertEqual(resp.status, 200)
                    up_team = parse_xml(resp.read()).find("./response/arena_team")
                    self.assertEqual(int(up_team.attrib["logo_version"]), initial_logo_ver + 1)
                    self.assertEqual(up_team.attrib["uniform_favorite_colors"], "1,2,3,")

                # Reload from disk confirms persistence
                reloaded = LocalProfile.from_name(tmp, "logo_e2e")
                self.assertEqual(reloaded.get_logo_bytes("0"), payload_main)

                # GET logo0.bin now returns uploaded bytes with updated ETag
                with urllib.request.urlopen(f"{base}/arena_teams_data/10001/logo0.bin", timeout=5) as resp:
                    self.assertEqual(resp.status, 200)
                    got_main = resp.read()
                    got_etag = resp.headers.get("ETag")
                self.assertEqual(got_main, payload_main)
                self.assertEqual(got_etag, hashlib.md5(payload_main).hexdigest())
                self.assertNotEqual(got_etag, default_etag)

                # Slot 2 falls back to custom MAIN LOGO until HAT HOME is explicitly uploaded
                with urllib.request.urlopen(f"{base}/arena_teams_data/10001/logo2.bin", timeout=5) as resp:
                    self.assertEqual(resp.status, 200)
                    self.assertEqual(resp.read(), payload_main)
                    self.assertEqual(resp.headers.get("ETag"), hashlib.md5(payload_main).hexdigest())

                # Upload HAT HOME (slot 2) and JERSEY AWAY (slot 5)
                for ctype, expected_slot, payload in (
                    ("HAT HOME", "2", b"ZLIB_HAT_HOME_PAYLOAD"),
                    ("JERSEY AWAY", "5", b"ZLIB_JERSEY_AWAY_PAYLOAD"),
                ):
                    body = urllib.parse.urlencode({
                        "creation_type": ctype,
                        "data": base64.b64encode(payload).decode("ascii"),
                    }).encode("utf-8")
                    r = urllib.request.Request(
                        f"{base}/arena_teams/upload_creation.xml",
                        data=body,
                        headers={"Content-Type": "application/x-www-form-urlencoded"},
                        method="POST",
                    )
                    with urllib.request.urlopen(r, timeout=5) as resp:
                        self.assertEqual(resp.status, 200)
                    with urllib.request.urlopen(f"{base}/arena_teams_data/10001/logo{expected_slot}.bin", timeout=5) as resp:
                        self.assertEqual(resp.status, 200)
                        self.assertEqual(resp.read(), payload)
                        self.assertEqual(resp.headers.get("ETag"), hashlib.md5(payload).hexdigest())
            finally:
                httpd.fls_server.shutdown()
                httpd.shutdown()
                httpd.server_close()

    def test_original_dd_rating_rules(self):
        with tempfile.TemporaryDirectory() as tmp:
            prof = LocalProfile.from_name(tmp, "rating_rules", online_id="PS3Player", stubs=1000)
            prof.data["team"]["created"] = True
            prof.data["team"]["name"] = "Brazil Holys"
            prof.save()
            router = Router(prof, RosterStore(), 10215)

            # 1. Play vs CPU win/loss -> rating unchanged (0)
            cpu_g = parse_xml(router.dispatch(
                "game_player.create_game_and_join_server_cpu",
                {"game[host_player_id]": "10001", "game[remote_player_id]": "0", "game[remote_team_id]": "6", "game[game_type]": "ARENA"},
                {},
            )[0]).find("./response/game").attrib["id"]
            cpu_res = parse_xml(router.dispatch(
                "game_player.post_stats",
                {"game_id": cpu_g, "stats[b_runs]": "0", "stats[opp_b_runs]": "0", "stats[is_complete]": "false", "stats[innings_played]": "1"},
                {},
            )[0]).find("./response/game")
            self.assertEqual(cpu_res.attrib["rating"], "1500")
            self.assertEqual(cpu_res.attrib["rating_change"], "0")
            self.assertEqual(prof.data["losses"], 1)

            # 2. Extra Innings win -> rating unchanged (0)
            xi_g = parse_xml(router.dispatch(
                "game_player.create_game_and_join_server",
                {"game[host_player_id]": "10001", "game[remote_player_id]": "20003", "game[remote_team_id]": "20003", "game[game_type]": "XI"},
                {},
            )[0]).find("./response/game").attrib["id"]
            xi_res = parse_xml(router.dispatch(
                "game_player.post_stats",
                {"game_id": xi_g, "stats[b_runs]": "4", "stats[opp_b_runs]": "1", "stats[is_complete]": "true", "stats[innings_played]": "9"},
                {},
            )[0]).find("./response/game")
            self.assertEqual(xi_res.attrib["rating"], "1500")
            self.assertEqual(xi_res.attrib["rating_change"], "0")
            self.assertEqual(prof.data["wins"], 1)

            # 3. Ranked Head-to-Head win (1500 vs 1600) -> Elo increases > 16, opponent drops equally
            h2h_win = parse_xml(router.dispatch(
                "game_player.create_game_and_join_server",
                {
                    "game[host_player_id]": "10001",
                    "game[host_team_id]": "10001",
                    "game[remote_player_id]": "55555",
                    "game[remote_team_id]": "55555",
                    "game[game_type]": "ARENA",
                    "game[opp_rating]": "1600",
                },
                {},
            )[0]).find("./response/game").attrib["id"]
            h2h_res = parse_xml(router.dispatch(
                "game_player.post_stats",
                {"game_id": h2h_win, "stats[b_runs]": "5", "stats[opp_b_runs]": "3", "stats[is_complete]": "true", "stats[innings_played]": "9"},
                {},
            )[0]).find("./response/game")
            delta_win = int(h2h_res.attrib["rating_change"])
            self.assertEqual(delta_win, 20)
            self.assertEqual(prof.data["rating"], 1520)

            h2h_sum = parse_xml(router.dispatch("arena_game.summary", {"id": h2h_win}, {})[0]).find("./response/arena_game_summary")
            self.assertEqual(h2h_sum.find("./home_team").attrib["rating_init"], "1500")
            self.assertEqual(h2h_sum.find("./home_team").attrib["rating_change"], "20")
            self.assertEqual(h2h_sum.find("./home_team").attrib["rating_end"], "1520")
            self.assertEqual(h2h_sum.find("./away_team").attrib["rating_init"], "1600")
            self.assertEqual(h2h_sum.find("./away_team").attrib["rating_change"], "-20")
            self.assertEqual(h2h_sum.find("./away_team").attrib["rating_end"], "1580")

            # History reports is_ai_game correctly
            hist = parse_xml(router.dispatch("game_archive.history", {}, {})[0]).find("./response/games")
            hist_by_id = {el.attrib["id"]: el.attrib for el in hist.findall("./game")}
            self.assertEqual(hist_by_id[cpu_g]["is_ai_game"], "true")
            self.assertEqual(hist_by_id[xi_g]["is_ai_game"], "true")
            self.assertEqual(hist_by_id[h2h_win]["is_ai_game"], "false")

            # 4. Ranked Head-to-Head forfeit / disconnect -> loss + Elo drop (no double settle on finish)
            h2h_fq = parse_xml(router.dispatch(
                "game_player.create_game_and_join_server",
                {
                    "game[host_player_id]": "10001",
                    "game[remote_player_id]": "66666",
                    "game[remote_team_id]": "66666",
                    "game[game_type]": "ARENA",
                    "game[opp_rating]": "1520",
                },
                {},
            )[0]).find("./response/game").attrib["id"]
            forf_res = parse_xml(router.dispatch("game_player.forfeit", {"game_id": h2h_fq}, {})[0]).find("./response/game")
            self.assertEqual(forf_res.attrib["status"], "forfeit")
            self.assertEqual(forf_res.attrib["rating_change"], "-16")
            self.assertEqual(prof.data["rating"], 1504)
            self.assertEqual(prof.data["losses"], 2)
            fin_again = parse_xml(router.dispatch("game_player.finish", {"game_id": h2h_fq}, {})[0]).find("./response/game")
            self.assertEqual(fin_again.attrib["rating"], "1504")
            self.assertEqual(prof.data["losses"], 2)

            # 5. Friendly Quit -> no W/L, no stubs, 0 rating change
            stubs_before = prof.stubs
            wins_before = prof.data["wins"]
            losses_before = prof.data["losses"]
            fq_g = parse_xml(router.dispatch(
                "game_player.create_game_and_join_server",
                {
                    "game[host_player_id]": "10001",
                    "game[remote_player_id]": "77777",
                    "game[remote_team_id]": "77777",
                    "game[game_type]": "ARENA",
                    "game[opp_rating]": "1500",
                },
                {},
            )[0]).find("./response/game").attrib["id"]
            fq_res = parse_xml(router.dispatch("game_player.friendly_quit", {"game_id": fq_g}, {})[0]).find("./response/game")
            self.assertEqual(fq_res.attrib["status"], "cancelled")
            self.assertEqual(fq_res.attrib["rating_change"], "0")
            self.assertEqual(prof.data["rating"], 1504)
            self.assertEqual(prof.data["wins"], wins_before)
            self.assertEqual(prof.data["losses"], losses_before)
            self.assertEqual(prof.stubs, stubs_before)
            fq_sum = parse_xml(router.dispatch("arena_game.summary", {"id": fq_g}, {})[0]).find("./response/arena_game_summary")
            self.assertEqual(fq_sum.attrib["winning_team"], "")
            self.assertEqual(fq_sum.find("./home_team").attrib["rating_change"], "0")
            self.assertEqual(fq_sum.find("./away_team").attrib["rating_change"], "0")

    def test_game_log_create_view_and_boxscore_schema(self):
        with tempfile.TemporaryDirectory() as tmp:
            prof = LocalProfile.from_name(tmp, "gamelog_box", online_id="PS3Player", stubs=1000)
            prof.data["team"]["created"] = True
            prof.data["team"]["name"] = "Brazil Holys"
            prof.save()
            router = Router(prof, RosterStore(), 10215)

            # Create a Play vs CPU game (Indians away=6, Brazil Holys home=10001)
            gid = parse_xml(router.dispatch(
                "game_player.create_game_and_join_server_cpu",
                {"game[host_player_id]": "10001", "game[remote_player_id]": "0", "game[remote_team_id]": "6", "game[game_type]": "ARENA"},
                {},
            )[0]).find("./response/game").attrib["id"]
            router.dispatch(
                "game_player.post_stats",
                {
                    "game_id": gid,
                    "stats[b_runs]": "3",
                    "stats[opp_b_runs]": "1",
                    "stats[b_hits]": "7",
                    "stats[opp_b_hits]": "4",
                    "stats[f_errors]": "0",
                    "stats[opp_f_errors]": "1",
                    "stats[innings_played]": "9",
                    "stats[is_complete]": "true",
                    "stats[win_p_name]": "Ivan Nova",
                    "stats[lose_p_name]": "Gavin Floyd",
                },
                {},
            )
            router.dispatch(
                "arena_player.update_stats",
                {"game_id": gid, "home_team": "10001", "away_team": "6", "cpu_team": "6", "home_won": "true", "inning": "9"},
                {},
            )

            # 1. Fallback game_log.view works BEFORE game_log.create is called (legacy games)
            fb_root = parse_xml(router.dispatch("game_log.view", {"game_id": gid}, {})[0])
            fb_gl = fb_root.find("./response/game_log")
            self.assertIsNotNone(fb_gl)
            self.assertEqual(fb_gl.attrib["game_id"], gid)
            self.assertIn("Brazil Holys 3", fb_gl.attrib["log_data"])
            self.assertIn("Indians 1", fb_gl.attrib["log_data"])
            fb_teams = fb_gl.findall("./boxscore/team")
            self.assertEqual(len(fb_teams), 2)
            self.assertEqual(fb_teams[0].attrib["team_name"], "Indians")
            self.assertEqual(fb_teams[1].attrib["team_name"], "Brazil Holys")
            for t_el in fb_teams:
                ls = t_el.find("./linescore")
                self.assertIsNotNone(ls)
                for attr in ("box_r", "box_h", "box_e"):
                    self.assertGreaterEqual(len(ls.attrib[attr].split(",")), 9)
                self.assertIsNotNone(t_el.find("./batting_totals"))
                self.assertIsNotNone(t_el.find("./pitching_totals"))
                self.assertIsNotNone(t_el.find("./batting_stats"))
                self.assertIsNotNone(t_el.find("./pitching_stats"))
                self.assertIsNotNone(t_el.find("./pinch_hitters"))
                self.assertIsNotNone(t_el.find("./pinch_runners"))
                self.assertIsNotNone(t_el.find("./highlights"))

            # 2. Enriched arena_game.details includes team metadata and linescore
            det = parse_xml(router.dispatch("arena_game.details", {"id": gid}, {})[0]).find("./response/arena_game_details")
            self.assertEqual(det.find("./home_team").attrib["name"], "Brazil Holys")
            self.assertEqual(det.find("./away_team").attrib["name"], "Indians")
            self.assertEqual(det.find("./linescore").attrib["home_runs"], "3")
            self.assertEqual(det.find("./linescore").attrib["away_runs"], "1")

            # 3. game_log.create with lenient concatenated JSON (trailing commas & .xxx floats)
            box_payload = (
                '{"innings":[{"inning":1,"home":2,"away":0},{"inning":2,"home":0,"away":1},],'
                '"home":{"hits":7,"runs":3,"errors":0},"away":{"hits":4,"runs":1,"errors":1}}'
                '{"team":{"player_id":10001,"team_id":10001,"team_name":"Brazil Holys",'
                '"batting_stats":[{"player_name":"J. Doe","ab":4,"r":1,"h":2,"rbi":2,"bb":0,"so":1,"avg":.500},],'
                '"batting_totals":{"ab":30,"r":3,"h":7,"rbi":3,"bb":2,"so":6},'
                '"pinch_hitters":[{"pinch_hitter":"R - Batted for Nova in the 7th."},],'
                '"pinch_runners":[],'
                '"pitching_stats":[{"player_name":"I. Nova","ip":9.0,"r":1,"h":4,"er":1,"bb":1,"so":8,"era":1.00},],'
                '"pitching_totals":{"ip":9.0,"r":1,"h":4,"er":1,"bb":1,"so":8},'
                '"highlights":[{"highlight":"HR","players":"J. Doe (1)"},]}}'
                '{"team":{"player_id":0,"team_id":6,"team_name":"Indians",'
                '"batting_stats":[{"player_name":"M. Brantley","ab":4,"r":1,"h":2,"rbi":0,"bb":0,"so":0,"avg":.500},],'
                '"pitching_stats":[{"player_name":"G. Floyd","ip":8.0,"r":3,"h":7,"er":3,"bb":2,"so":5,"era":3.38},]}}'
            )
            log_text = "Top 1st: Indians score 0\nBottom 1st: J. Doe hits 2-run HR\nFinal: Brazil Holys 3, Indians 1"
            _, ok = router.dispatch(
                "game_log.create",
                {"game_id": gid, "stadium_id": "1", "log_data": log_text, "boxscore": box_payload},
                {},
            )
            self.assertTrue(ok)

            # game_log.view returns exact parsed XML with away=teams[0], home=teams[1], and preserved newlines
            gl_el = parse_xml(router.dispatch("game_log.view", {"game_id": gid}, {})[0]).find("./response/game_log")
            self.assertEqual(gl_el.attrib["log_data"], log_text)
            teams = gl_el.findall("./boxscore/team")
            self.assertEqual(len(teams), 2)
            # Reordered by team_id so away (Indians=6) is [0] and home (Brazil Holys=10001) is [1]
            self.assertEqual(teams[0].attrib["team_id"], "6")
            self.assertEqual(teams[1].attrib["team_id"], "10001")
            self.assertTrue(teams[1].find("./linescore").attrib["box_r"].startswith("2,0,"))
            self.assertTrue(teams[0].find("./linescore").attrib["box_r"].startswith("0,1,"))
            b0 = teams[1].find("./batting_stats/batting_stat")
            self.assertEqual(b0.attrib["player_name"], "J. Doe")
            self.assertEqual(b0.attrib["avg"], "0.500")
            self.assertEqual(teams[1].find("./batting_totals").attrib["h"], "7")
            self.assertEqual(teams[1].find("./pitching_stats/pitching_stat").attrib["era"], "1.00")
            self.assertEqual(teams[1].find("./pinch_hitters/pinch_hitter").attrib["pinch_hitter"], "R - Batted for Nova in the 7th.")
            self.assertEqual(teams[1].find("./highlights/highlight").attrib["highlight"], "HR")
            self.assertEqual(teams[1].find("./highlights/highlight").attrib["players"], "J. Doe (1)")

    def test_standings_vs_history_original_rules(self):
        with tempfile.TemporaryDirectory() as tmp:
            prof = LocalProfile.from_name(tmp, "standings_hist", online_id="PS3Player", stubs=1000)
            prof.data["team"]["created"] = True
            prof.data["team"]["name"] = "Brazil Holys"
            prof.save()
            router = Router(prof, RosterStore(), 10215)

            # Play vs CPU win with 2 HR / 1 SB -> appears in History, does NOT affect Standings W/L
            cpu_g = parse_xml(router.dispatch(
                "game_player.create_game_and_join_server_cpu",
                {"game[host_player_id]": "10001", "game[remote_player_id]": "0", "game[remote_team_id]": "6", "game[game_type]": "ARENA"},
                {},
            )[0]).find("./response/game").attrib["id"]
            router.dispatch(
                "game_player.post_stats",
                {
                    "game_id": cpu_g,
                    "stats[b_runs]": "4",
                    "stats[opp_b_runs]": "1",
                    "stats[b_hr]": "2",
                    "stats[b_stolen_bases]": "1",
                    "stats[is_complete]": "true",
                    "stats[innings_played]": "9",
                },
                {},
            )

            # Extra Innings loss -> appears in History, does NOT affect Standings W/L
            xi_g = parse_xml(router.dispatch(
                "game_player.create_game_and_join_server",
                {"game[host_player_id]": "10001", "game[remote_player_id]": "20001", "game[remote_team_id]": "20001", "game[game_type]": "XI"},
                {},
            )[0]).find("./response/game").attrib["id"]
            router.dispatch(
                "game_player.post_stats",
                {"game_id": xi_g, "stats[b_runs]": "1", "stats[opp_b_runs]": "5", "stats[is_complete]": "true", "stats[innings_played]": "9"},
                {},
            )

            st_cpu = parse_xml(router.dispatch("arena_team_stats.view", {"tier": "ALL"}, {})[0]).find("./response")
            my_st = st_cpu.find("./my_stats")
            self.assertEqual(my_st.attrib["wins"], "0")
            self.assertEqual(my_st.attrib["losses"], "0")
            self.assertEqual(my_st.attrib["hr"], "2")
            self.assertEqual(my_st.attrib["sb"], "1")
            my_row = next(p for p in st_cpu.findall("./leaderboard/player") if p.attrib["player_id"] == "10001")
            self.assertEqual(my_row.attrib["wins"], "0")
            self.assertEqual(my_row.attrib["losses"], "0")
            self.assertEqual(my_row.attrib["hr"], "2")
            self.assertEqual(my_row.attrib["sb"], "1")

            # Ranked H2H win -> DOES increment Standings W/L
            h2h_g = parse_xml(router.dispatch(
                "game_player.create_game_and_join_server",
                {"game[host_player_id]": "10001", "game[remote_player_id]": "55555", "game[remote_team_id]": "55555", "game[game_type]": "ARENA"},
                {},
            )[0]).find("./response/game").attrib["id"]
            router.dispatch(
                "game_player.post_stats",
                {"game_id": h2h_g, "stats[b_runs]": "3", "stats[opp_b_runs]": "0", "stats[is_complete]": "true", "stats[innings_played]": "9"},
                {},
            )
            st_h2h = parse_xml(router.dispatch("arena_team_stats.view", {"tier": "ALL"}, {})[0]).find("./response/my_stats")
            self.assertEqual(st_h2h.attrib["wins"], "1")
            self.assertEqual(st_h2h.attrib["losses"], "0")
            self.assertEqual(st_h2h.attrib["hr"], "2")
            self.assertEqual(st_h2h.attrib["sb"], "1")

            # Legacy game with host_team_id=0 (slot index) resolves home_team to player 10001 & respects home_won
            prof.data["games"].append({
                "id": 999001,
                "game_id": 999001,
                "game_type": "ARENA",
                "host_player_id": 10001,
                "host_team_id": 0,
                "remote_player_id": 0,
                "remote_team_id": 1,
                "won": True,
                "home_won": "false",
                "my_runs": 0,
                "opp_runs": 0,
                "innings": 1,
                "timestamp": "2026-12-25T14:29:32Z",
            })
            hist = parse_xml(router.dispatch("game_archive.history", {"game_type": "ALL", "page": "1"}, {})[0]).find("./response/games")
            leg = next(el for el in hist.findall("./game") if el.attrib["id"] == "999001")
            self.assertEqual(leg.attrib["home_player_id"], "10001")
            self.assertEqual(leg.attrib["away_player_id"], "1")
            self.assertEqual(leg.attrib["winning_mlb_team_id"], "1")  # home_won="false" -> away Red Sox won
            sum_leg = parse_xml(router.dispatch("arena_game.summary", {"id": "999001"}, {})[0]).find("./response/arena_game_summary")
            self.assertEqual(sum_leg.attrib["winning_team"], "Red Sox")

    def test_achievements_categories_and_stub_claiming(self):
        with tempfile.TemporaryDirectory() as tmp:
            prof = LocalProfile.from_name(tmp, "ach_claim", online_id="PS3Player", stubs=1000)
            router = Router(prof, RosterStore(), 10215)

            # Fresh profile: 3 categories, 16 achievements mapped 1-to-1 to FRONTEND.TX3 textures, 0 claimed
            fresh = parse_xml(router.dispatch("arena_achievements.view", {}, {})[0]).find("./response/arena_achievements")
            self.assertEqual(fresh.attrib["count"], "16")
            self.assertEqual(fresh.attrib["categories"], "3")
            cats = fresh.findall("./achievement_catagory")
            self.assertEqual(
                [c.attrib["name"] for c in cats],
                ["Season & Division", "Batting", "Pitching"],
            )
            self.assertEqual(len(cats[0].findall("./achievement")), 8)
            all_ach = fresh.findall("./achievement_catagory/achievement")
            self.assertEqual(len(all_ach), 16)
            expected_logos = {
                "achievement_st", "achievement_ss", "achievement_ds", "achievement_cs", "achievement_ws",
                "achievement_win", "achievement_divisionpennant", "achievement_champions",
                "achievement_battingtitle", "achievement_hrtitle", "achievement_rbititle",
                "achievement_stolenbasetitle", "achievement_hankaaronaward", "achievement_triplecrown",
                "achievement_strikeoutking", "achievement_deliveryman",
            }
            self.assertEqual({a.attrib["logo"] for a in all_ach}, expected_logos)
            self.assertTrue(all(a.attrib["claimed"] == "false" for a in all_ach))
            self.assertEqual(prof.stubs, 1000)

            # Complete 5 milestones: 5 games (+100 +200), 1 win (+250), 5 HR (+300), 25 K (+400) = +1250
            prof.data["games"] = [{"id": i + 1, "won": i == 0} for i in range(5)]
            prof.data["wins"] = 1
            prof.data["team_stats"] = {"b_hr": 5, "p_k": 25}
            prof.save()

            stubs_before = prof.stubs
            res = parse_xml(router.dispatch("arena_achievements.view", {}, {})[0]).find("./response/arena_achievements")
            self.assertEqual(prof.stubs, stubs_before + 1250)

            by_name = {a.attrib["name"]: a.attrib for a in res.findall("./achievement_catagory/achievement")}
            for title in ("Spring Training", "Regular Season", "First Victory", "Home Run Title", "Strikeout King"):
                self.assertEqual(by_name[title]["completed"], "true")
                self.assertEqual(by_name[title]["claimed"], "true")
                self.assertIn("Claimed", by_name[title]["details2"])

            budget_el = parse_xml(router.dispatch("arena_team.view_budget", {}, {})[0]).find("./response/arena_team")
            self.assertEqual(int(budget_el.attrib["stubs"]), stubs_before + 1250)
            self.assertEqual(int(budget_el.attrib["budget"]), stubs_before + 1250)

            # Second dispatch and reload from disk must NOT double-credit Stubs
            router.dispatch("arena_achievements.view", {}, {})
            self.assertEqual(prof.stubs, stubs_before + 1250)
            reloaded = LocalProfile.from_name(tmp, "ach_claim")
            self.assertEqual(reloaded.stubs, stubs_before + 1250)
            self.assertEqual(len(reloaded.data["achievements_claimed"]), 5)

    def test_roster_bio_sec_pos_and_arena_career_stats(self):
        roster_zip = Path(__file__).resolve().parent / "content" / "live_roster.zip"
        players = load_roster_players(str(roster_zip))
        by_name = {(p["first_name"], p["last_name"]): p for p in players}

        duda = by_name[("Lucas", "Duda")]
        self.assertEqual(duda["age"], 29)
        self.assertEqual(duda["height"], 76)
        self.assertEqual(duda["weight"], 255)
        self.assertEqual(duda["service_years"], 5)
        self.assertTrue(duda["secondary_pos_lf"])
        self.assertTrue(duda["secondary_pos_rf"])
        self.assertFalse(duda["secondary_pos_1b"])
        self.assertFalse(duda["secondary_pos_c"])

        kershaw = by_name[("Clayton", "Kershaw")]
        self.assertEqual(kershaw["age"], 27)
        self.assertEqual(kershaw["height"], 75)
        self.assertEqual(kershaw["weight"], 225)
        self.assertEqual(kershaw["service_years"], 7)

        zobrist = by_name[("Ben", "Zobrist")]
        self.assertTrue(zobrist["secondary_pos_ss"])
        self.assertTrue(zobrist["secondary_pos_lf"])
        self.assertTrue(zobrist["secondary_pos_cf"])
        self.assertTrue(zobrist["secondary_pos_rf"])
        self.assertFalse(zobrist["secondary_pos_2b"])

        norris = by_name[("Derek", "Norris")]
        self.assertEqual(norris["season_2014"]["ab"], 385)
        self.assertEqual(norris["season_2014"]["h"], 104)
        self.assertEqual(norris["season_2014"]["hr"], 10)
        self.assertEqual(norris["season_2014"]["rbi"], 55)
        self.assertEqual(norris["season_2014"]["sb"], 2)
        self.assertEqual(norris["season_2014"]["so"], 86)

        with tempfile.TemporaryDirectory() as tmp:
            store = RosterStore(Path(__file__).resolve().parent / "content")
            prof = LocalProfile.from_name(tmp, "stats_test", online_id="PS3Player")
            # Simulate a legacy saved card lacking bio/historical fields in inventory.
            prof.data["inventory"]["14452"] = {
                "id": 14452,
                "roster_player_id": 14452,
                "first_name": "Lucas",
                "last_name": "Duda",
                "position": "1B",
                "ovr": 76,
            }
            prof.data["inventory"]["14963"] = {
                "id": 14963,
                "roster_player_id": 14963,
                "first_name": "Derek",
                "last_name": "Norris",
                "position": "C",
                "ovr": 78,
            }
            prof.data["inventory"]["8913"] = {
                "id": 8913,
                "roster_player_id": 8913,
                "first_name": "Clayton",
                "last_name": "Kershaw",
                "position": "P",
                "role": "SP",
                "is_pitcher": 1,
                "ovr": 99,
            }
            prof.data["squad"]["lineup"] = [14452, 14963]
            prof.data["squad"]["starters"] = [8913]
            prof.save()
            router = Router(prof, store, 10215)
            router.dispatch("arena_team.create", {"name": "Mets Test", "abbreviation": "NYM"}, {})

            ap_xml = router.dispatch("arena_team.view", {}, {})[0]
            ap_root = parse_xml(ap_xml)
            ap_map = {el.attrib["id"]: el.attrib for el in ap_root.findall("./response/arena_players/arena_player")}

            duda_ap = ap_map["14452"]
            self.assertEqual(duda_ap["age"], "29")
            self.assertEqual(duda_ap["height"], "76")
            self.assertEqual(duda_ap["weight"], "155")  # EBOOT stores lbs - 100
            self.assertEqual(duda_ap["service_years"], "5")
            self.assertEqual(duda_ap["secondary_pos_lf"], "true")
            self.assertEqual(duda_ap["secondary_pos_rf"], "true")
            self.assertEqual(duda_ap["career_stats"], "1:514,130,30,92,3,135|28:1618,402,74,245,5,436")
            self.assertTrue(duda_ap["perm_stats"].startswith("B:153,514,130,27,0,30,74,92,135,69,"))

            norris_ap = ap_map["14963"]
            self.assertEqual(norris_ap["career_stats"], "1:385,104,10,55,2,86|28:858,211,26,119,12,223")
            self.assertTrue(norris_ap["perm_stats"].startswith("B:127,385,104,19,1,10,46,55,86,54,"))

            kershaw_ap = ap_map["8913"]
            self.assertEqual(kershaw_ap["weight"], "125")
            self.assertEqual(kershaw_ap["career_stats"], "1:39,595,21,3,0,239|28:380,4135,98,49,0,1445")
            self.assertTrue(kershaw_ap["perm_stats"].startswith("P:27,21,3,0,"))
            self.assertIn(",39,", kershaw_ap["perm_stats"])
            self.assertIn(",239,595,", kershaw_ap["perm_stats"])

            # arena_team.view_player & view_card both enrich cleanly
            vp = parse_xml(router.dispatch("arena_team.view_player", {"id": "14452"}, {})[0]).find("./response/arena_player")
            self.assertEqual(vp.attrib["career_stats"], "1:514,130,30,92,3,135|28:1618,402,74,245,5,436")
            self.assertEqual(vp.attrib["weight"], "155")
            self.assertTrue(vp.attrib["perm_stats"].startswith("B:153,514,130,27,0,30,74,92,135,69,"))

            vc = parse_xml(router.dispatch("arena_player.view_card", {"id": "14452"}, {})[0]).find("./response/player")
            self.assertEqual(vc.attrib["htwt_v"], "6'4\"/255 LBS")

    def test_step1_dd_tab_xi_standings_hsv_and_legend_filter(self):
        from dd import XI_CPU_TEAM_BY_ID, _compute_xi_team_ratings, team_xml_for_id

        content_dir = Path(__file__).resolve().parent / "content"
        zip_path = content_dir / "live_roster.zip"
        rosters = RosterStore(content_dir) if zip_path.is_file() else RosterStore()
        roster = rosters.load_players() if zip_path.is_file() else None

        with tempfile.TemporaryDirectory() as tmp:
            prof = LocalProfile.from_name(tmp, "step1_test", online_id="PS3Player", roster_players=roster)
            prof.data["team"]["created"] = True
            prof.save()
            router = Router(prof, rosters, 10215)

            # 1. Created DD player appears in My Squad DD star tab (current_tab=0)
            dd_before = parse_xml(
                router.dispatch("arena_squad.view_inventory", {"filter_pos_name": "DD"}, {})[0]
            ).find("./response")
            self.assertEqual(dd_before.find("./current_tab").attrib["current_tab"], "0")
            self.assertEqual(len(dd_before.findall("./arena_cards/arena_card")), 0)

            router.dispatch(
                "arena_player.create_dd_player",
                {"first_name": "My", "last_name": "Legend", "age": "24", "jersey_number": "7"},
                {},
            )
            dd_after = parse_xml(
                router.dispatch("arena_squad.view_inventory", {"filter_pos_name": "DD"}, {})[0]
            ).find("./response")
            self.assertEqual(dd_after.find("./current_tab").attrib["current_tab"], "0")
            dd_cards = dd_after.findall("./arena_cards/arena_card")
            self.assertEqual([c.attrib["id"] for c in dd_cards], ["99001"])

            # 2. Standings emits computed XI team ratings (not hardcoded 70/70/65/70/70/70)
            st = parse_xml(
                router.dispatch("arena_team_stats.view", {"tier": "ALL", "sort_column": "rating", "sort_order": "desc"}, {})[0]
            ).find("./response/leaderboard")
            xi_expected = _compute_xi_team_ratings(XI_CPU_TEAM_BY_ID[20006], roster)
            xi_row = next(p for p in st.findall("./player") if p.attrib["team_id"] == "20006")
            self.assertEqual(xi_row.attrib["topstatv1"], str(xi_expected["con_val"]))
            self.assertEqual(xi_row.attrib["topstatv2"], str(xi_expected["pwr_val"]))
            self.assertEqual(xi_row.attrib["topstatv3"], str(xi_expected["spd_val"]))
            self.assertEqual(xi_row.attrib["topstatv4"], str(xi_expected["def_val"]))
            self.assertEqual(xi_row.attrib["topstatv5"], str(xi_expected["pit_val"]))
            self.assertEqual(xi_row.attrib["topstatv6"], str(xi_expected["ovr_val"]))
            self.assertNotEqual(
                (xi_row.attrib["topstatv1"], xi_row.attrib["topstatv2"], xi_row.attrib["topstatv3"],
                 xi_row.attrib["topstatv4"], xi_row.attrib["topstatv5"], xi_row.attrib["topstatv6"]),
                ("70", "70", "65", "70", "70", "70"),
            )

            # 3. Fallback team_xml_for_id and summary/history HSV for XI team 20004 (raw hue=355) are PS3 bytes (0..255)
            fb_el = ET.fromstring(team_xml_for_id(prof, 99999))
            self.assertEqual(
                (int(fb_el.attrib["primary_hue"]), int(fb_el.attrib["primary_saturation"]), int(fb_el.attrib["primary_brightness"])),
                _hsv_to_ps3(210, 80, 65),
            )
            self.assertEqual(
                (int(fb_el.attrib["secondary_hue"]), int(fb_el.attrib["secondary_saturation"]), int(fb_el.attrib["secondary_brightness"])),
                _hsv_to_ps3(0, 0, 95),
            )
            self.assertEqual(
                (int(fb_el.attrib["tertiary_hue"]), int(fb_el.attrib["tertiary_saturation"]), int(fb_el.attrib["tertiary_brightness"])),
                _hsv_to_ps3(35, 90, 85),
            )

            g_id = parse_xml(router.dispatch(
                "game_player.create_game_and_join_server",
                {"game[host_player_id]": "10001", "game[remote_player_id]": "20004", "game[remote_team_id]": "20004", "game[game_type]": "XI"},
                {},
            )[0]).find("./response/game").attrib["id"]
            router.dispatch(
                "game_player.post_stats",
                {"game_id": g_id, "stats[b_runs]": "4", "stats[opp_b_runs]": "2", "stats[is_complete]": "true", "stats[innings_played]": "9"},
                {},
            )
            expected_20004 = _hsv_to_ps3(355, 82, 68)
            summary_el = parse_xml(
                router.dispatch("arena_game.summary", {"game_id": g_id}, {})[0]
            ).find("./response/arena_game_summary")
            self.assertEqual(
                (int(summary_el.attrib["away_primary_hue"]), int(summary_el.attrib["away_primary_saturation"]), int(summary_el.attrib["away_primary_brightness"])),
                expected_20004,
            )
            for k in ("home_primary_hue", "home_primary_saturation", "home_primary_brightness",
                      "away_primary_hue", "away_primary_saturation", "away_primary_brightness",
                      "win_primary_hue", "win_primary_saturation", "win_primary_brightness",
                      "lose_primary_hue", "lose_primary_saturation", "lose_primary_brightness"):
                self.assertTrue(0 <= int(summary_el.attrib[k]) <= 255, f"{k}={summary_el.attrib[k]}")

            hist_game = next(
                el for el in parse_xml(router.dispatch("game_archive.history", {"game_type": "ALL", "page": "1"}, {})[0]).findall("./response/games/game")
                if el.attrib["id"] == g_id
            )
            self.assertEqual(
                (int(hist_game.attrib["away_primary_hue"]), int(hist_game.attrib["away_primary_saturation"]), int(hist_game.attrib["away_primary_brightness"])),
                expected_20004,
            )

            # 4. Marketplace dynamic_filters exposes LEGEND and filtering returns Legends when live_roster.zip is loaded
            mv = parse_xml(
                router.dispatch("marketplace.view", {"page": "1", "main_filter": "MLB_PLAYER"}, {})[0]
            ).find("./response")
            dyn_val = mv.find("./dynamic_filters").attrib["dynamic_filter"]
            self.assertIn("LEGEND", dyn_val.split(","))
            if roster:
                mv_leg = parse_xml(
                    router.dispatch("marketplace.view", {"page": "1", "main_filter": "LEGEND"}, {})[0]
                ).findall("./response/items/item")
                self.assertGreater(len(mv_leg), 0)
                for item in mv_leg:
                    self.assertTrue(item.attrib.get("i_am_legend") == "true" or item.attrib.get("rarity_id") == "5")

    def test_step2_2015_player_stats_summary_boxscore_and_difficulty_picks(self):
        import random

        content_dir = Path(__file__).resolve().parent / "content"
        zip_path = content_dir / "live_roster.zip"
        rosters = RosterStore(content_dir) if zip_path.is_file() else RosterStore()
        roster = rosters.load_players() if zip_path.is_file() else None

        with tempfile.TemporaryDirectory() as tmp:
            prof = LocalProfile.from_name(tmp, "step2_test", online_id="PS3Player", roster_players=roster)
            prof.data["team"]["created"] = True
            prof.data["team"]["name"] = "Step Two Squad"
            prof.data["inventory"]["7001"] = {
                "id": 7001, "item_id": 7001, "type_id": 0, "roster_player_id": 7001,
                "name": "John Doe", "first_name": "John", "last_name": "Doe",
                "position": "CF", "is_pitcher": 0, "ovr": 84, "rank": 84, "rarity_id": 2,
                "team_id": 2, "mlb_team_id": 2, "original_team_id": 2,
                "season_2014": {"ab": 400, "h": 110, "hr": 15, "rbi": 60, "sb": 10, "so": 80, "avg": ".275"},
                "career_stats": {"ab": 1000, "h": 280, "hr": 40, "rbi": 150, "sb": 20, "so": 200, "avg": ".280"},
            }
            prof.data["inventory"]["7002"] = {
                "id": 7002, "item_id": 7002, "type_id": 0, "roster_player_id": 7002,
                "name": "Ivan Nova", "first_name": "Ivan", "last_name": "Nova",
                "position": "P", "role": "SP", "is_pitcher": 1, "ovr": 80, "rank": 80, "rarity_id": 2,
                "team_id": 2, "mlb_team_id": 2, "original_team_id": 2,
                "season_2014": {"w": 10, "l": 7, "er": 50, "so": 110, "sv": 0, "ip_thirds": 300, "ip": "100.0", "era": "4.50"},
                "career_stats": {"w": 40, "l": 30, "er": 200, "so": 400, "sv": 0, "ip_thirds": 1200, "ip": "400.0", "era": "4.50"},
            }
            prof.data["squad"]["lineup"][0] = 7001
            prof.data["squad"]["starters"][0] = 7002
            prof.save()
            router = Router(prof, rosters, 10215)

            gid = parse_xml(router.dispatch(
                "game_player.create_game_and_join_server_cpu",
                {"game[host_player_id]": "10001", "game[remote_player_id]": "0", "game[remote_team_id]": "6", "game[game_type]": "ARENA"},
                {},
            )[0]).find("./response/game").attrib["id"]
            router.dispatch(
                "game_player.post_stats",
                {
                    "game_id": gid,
                    "stats[b_runs]": "3", "stats[opp_b_runs]": "1",
                    "stats[b_hits]": "7", "stats[opp_b_hits]": "4",
                    "stats[f_errors]": "0", "stats[opp_f_errors]": "1",
                    "stats[innings_played]": "9", "stats[is_complete]": "true",
                    "stats[win_p_name]": "Ivan Nova",
                    "stats[lose_p_name]": "Gavin Floyd",
                },
                {},
            )
            router.dispatch(
                "arena_player.update_stats",
                {"game_id": gid, "home_team": "10001", "away_team": "6", "cpu_team": "6", "skill_level": "5", "home_won": "true", "inning": "9"},
                {},
            )

            box_payload = json.dumps([
                {
                    "innings": [
                        {"inning": 1, "home": 2, "away": 0},
                        {"inning": 2, "home": 0, "away": 0},
                        {"inning": 3, "home": 0, "away": 1},
                        {"inning": 4, "home": 0, "away": 0},
                        {"inning": 5, "home": 1, "away": 0},
                        {"inning": 6, "home": 0, "away": 0},
                        {"inning": 7, "home": 0, "away": 0},
                        {"inning": 8, "home": 0, "away": 0},
                        {"inning": 9, "home": 0, "away": 0},
                    ],
                    "home": {"runs": 3, "hits": 7, "errors": 0},
                    "away": {"runs": 1, "hits": 4, "errors": 1},
                },
                {
                    "team": {
                        "team_id": 6,
                        "team_name": "Indians",
                        "batting_stats": [{"player_name": "M. Brantley", "ab": 4, "r": 1, "h": 1, "rbi": 1, "bb": 0, "so": 1}],
                        "pitching_stats": [{"player_name": "G. Floyd", "ip": "8.0", "r": 3, "h": 7, "er": 3, "bb": 1, "so": 6}],
                    }
                },
                {
                    "team": {
                        "team_id": 10001,
                        "team_name": "Step Two Squad",
                        "batting_stats": [{"player_name": "J. Doe", "ab": 4, "r": 2, "h": 3, "rbi": 3, "bb": 0, "so": 1}],
                        "pitching_stats": [{"player_name": "I. Nova", "ip": "9.0", "r": 1, "h": 4, "er": 1, "bb": 1, "so": 9}],
                        "highlights": [
                            {"highlight": "HR", "players": "J. Doe (2)"},
                            {"highlight": "SB", "players": "J. Doe"},
                        ],
                    }
                },
            ])
            router.dispatch("game_log.create", {"game_id": gid, "log_data": "Final: 3-1", "boxscore": box_payload}, {})
            # Idempotent replay must NOT double count 2015 stats
            router.dispatch("game_log.create", {"game_id": gid, "log_data": "Final: 3-1", "boxscore": box_payload}, {})

            h_s15 = prof.data["inventory"]["7001"]["season_2015"]
            self.assertEqual((h_s15["ab"], h_s15["h"], h_s15["hr"], h_s15["rbi"], h_s15["sb"], h_s15["so"], h_s15["avg"]), (4, 3, 2, 3, 1, 1, ".750"))
            p_s15 = prof.data["inventory"]["7002"]["season_2015"]
            self.assertEqual((p_s15["w"], p_s15["l"], p_s15["er"], p_s15["so"], p_s15["ip"], p_s15["era"]), (1, 0, 1, 9, "9.0", "1.00"))

            # PlayerCard shows real 2015 row and updated CAR totals
            h_card = parse_xml(router.dispatch("arena_player.view_card", {"id": "7001"}, {})[0]).find("./response/statgrid")
            cols_h = {c.attrib["header"]: {s.attrib["name"]: s.attrib["value"] for s in c.findall("./stat")} for c in h_card.findall("./statcol")}
            self.assertEqual(cols_h["AVG"]["2015 AVG"], ".750")
            self.assertEqual(cols_h["HR"]["2015 HR"], "2")
            self.assertEqual(cols_h["HR"]["CAR HR"], "42")
            self.assertEqual(cols_h["AB"]["CAR AB"], "1004")

            p_card = parse_xml(router.dispatch("arena_player.view_card", {"id": "7002"}, {})[0]).find("./response/statgrid")
            cols_p = {c.attrib["header"]: {s.attrib["name"]: s.attrib["value"] for s in c.findall("./stat")} for c in p_card.findall("./statcol")}
            self.assertEqual(cols_p["W"]["2015 W"], "1")
            self.assertEqual(cols_p["SO"]["2015 SO"], "9")
            self.assertEqual(cols_p["IP"]["2015 IP"], "9.0")
            self.assertEqual(cols_p["W"]["CAR W"], "41")
            self.assertEqual(cols_p["SO"]["CAR SO"], "409")

            # arena_team.view emits slot 0: for C++ hook
            ap_map = {el.attrib["id"]: el.attrib for el in parse_xml(router.dispatch("arena_team.view", {}, {})[0]).findall("./response/arena_players/arena_player")}
            self.assertTrue(ap_map["7001"]["career_stats"].startswith("0:4,3,2,3,1,1|"))
            self.assertTrue(ap_map["7002"]["career_stats"].startswith("0:1,27,1,0,0,9|"))

            # Real linescore, winning/losing pitcher stats, and POTG in summary & history
            summ = parse_xml(router.dispatch("arena_game.summary", {"game_id": gid}, {})[0]).find("./response/arena_game_summary")
            inns = {int(el.attrib["inning"]): (int(el.attrib["away"]), int(el.attrib["home"])) for el in summ.findall("./linescore/inning")}
            self.assertEqual(inns[1], (0, 2))
            self.assertEqual(inns[2], (0, 0))
            self.assertEqual(inns[3], (1, 0))
            self.assertEqual(inns[5], (0, 1))
            wp = summ.find("./winning_pitcher")
            self.assertEqual((wp.attrib["first_name"], wp.attrib["last_name"]), ("Ivan", "Nova"))
            self.assertEqual((wp.attrib["stat1_name"], wp.attrib["stat1_val"], wp.attrib["stat4_name"], wp.attrib["stat4_val"]), ("IP", "9.0", "SO", "9"))
            lp = summ.find("./losing_pitcher")
            self.assertEqual((lp.attrib["first_name"], lp.attrib["last_name"]), ("Gavin", "Floyd"))
            self.assertEqual((lp.attrib["stat1_name"], lp.attrib["stat1_val"], lp.attrib["stat4_name"], lp.attrib["stat4_val"]), ("IP", "8.0", "SO", "6"))
            potg = summ.find("./potg")
            self.assertEqual((potg.attrib["first_name"], potg.attrib["last_name"]), ("John", "Doe"))
            self.assertEqual((potg.attrib["stat3_name"], potg.attrib["stat3_val"]), ("HR", "2"))

            hist_g = next(el for el in parse_xml(router.dispatch("game_archive.history", {"game_type": "ALL", "page": "1"}, {})[0]).findall("./response/games/game") if el.attrib["id"] == gid)
            self.assertEqual(hist_g.attrib["home_runs_1"], "2")
            self.assertEqual(hist_g.attrib["home_runs_2"], "0")
            self.assertEqual(hist_g.attrib["home_runs_5"], "1")
            self.assertEqual(hist_g.attrib["away_runs_3"], "1")

            # Difficulty-weighted postgame picks: Legend win yields better avg rarity than Rookie win or Legend loss
            pool = roster if roster else [
                {"id": 8000 + i, "roster_player_id": 8000 + i, "first_name": "P", "last_name": str(i),
                 "position": "CF", "is_pitcher": 0, "ovr": 65 + r * 8, "rarity_id": r, "team_id": 1}
                for r in range(5) for i in range(r * 20, r * 20 + 20)
            ]
            def _avg_rar(skill, won):
                rng = random.Random(42)
                total_r = 0
                trials = 10
                for _ in range(trials):
                    cands, _w, _l = prof.create_postgame_picks(pool, skill_level=skill, won=won, rng=rng)
                    total_r += sum(int(c.get("rarity_id", 0)) for c in cands)
                return total_r / (trials * 10)

            avg_rookie = _avg_rar("1", True)
            avg_legend_win = _avg_rar("5", True)
            avg_legend_loss = _avg_rar("5", False)
            self.assertGreater(avg_legend_win, avg_rookie)
            self.assertGreater(avg_legend_win, avg_legend_loss)

    def test_real_game_100014_boxscore_format(self):
        content_dir = Path(__file__).resolve().parent / "content"
        zip_path = content_dir / "live_roster.zip"
        rosters = RosterStore(content_dir) if zip_path.is_file() else RosterStore()
        roster = rosters.load_players() if zip_path.is_file() else None

        with tempfile.TemporaryDirectory() as tmp:
            prof = LocalProfile.from_name(tmp, "real_100014", online_id="PS3Player", roster_players=roster)
            prof.data["team"]["created"] = True
            prof.data["team"]["name"] = "Holys"
            prof.data["inventory"]["3897"] = {"id": 3897, "item_id": 3897, "type_id": 0, "roster_player_id": 3897, "name": "Troy Tulowitzki", "first_name": "Troy", "last_name": "Tulowitzki", "position": "SS", "is_pitcher": 0, "ovr": 96, "rank": 96, "rarity_id": 4, "team_id": 26, "mlb_team_id": 26}
            prof.data["inventory"]["14452"] = {"id": 14452, "item_id": 14452, "type_id": 0, "roster_player_id": 14452, "name": "Lucas Duda", "first_name": "Lucas", "last_name": "Duda", "position": "1B", "is_pitcher": 0, "ovr": 76, "rank": 76, "rarity_id": 1, "team_id": 18, "mlb_team_id": 18}
            prof.data["inventory"]["14581"] = {"id": 14581, "item_id": 14581, "type_id": 0, "roster_player_id": 14581, "name": "Jason Kipnis", "first_name": "Jason", "last_name": "Kipnis", "position": "2B", "is_pitcher": 0, "ovr": 82, "rank": 82, "rarity_id": 2, "team_id": 6, "mlb_team_id": 6}
            prof.data["inventory"]["15512"] = {"id": 15512, "item_id": 15512, "type_id": 0, "roster_player_id": 15512, "name": "Tyler Matzek", "first_name": "Tyler", "last_name": "Matzek", "position": "P", "role": "SP", "is_pitcher": 1, "ovr": 76, "rank": 76, "rarity_id": 1, "team_id": 26, "mlb_team_id": 26}
            prof.data["squad"]["lineup"] = [3897, 14452, 14581]
            prof.data["squad"]["starters"] = [15512]
            prof.save()
            router = Router(prof, rosters, 10215)

            gid = parse_xml(router.dispatch(
                "game_player.create_game_and_join_server",
                {"game[host_player_id]": "10001", "game[host_team_id]": "1", "game[remote_player_id]": "0", "game[remote_team_id]": "0", "game[game_type]": "ARENA"},
                {},
            )[0]).find("./response/game").attrib["id"]
            router.dispatch(
                "game_player.post_stats",
                {
                    "game_id": gid,
                    "stats[b_runs]": "0", "stats[opp_b_runs]": "3",
                    "stats[b_hits]": "0", "stats[opp_b_hits]": "3",
                    "stats[innings_played]": "2", "stats[is_complete]": "false",
                    "stats[win_p_name]": "Chris Tillman", "stats[lose_p_name]": "Tyler Matzek",
                },
                {},
            )
            router.dispatch(
                "arena_player.update_stats",
                {
                    "game_id": gid, "home_team": "10001", "away_team": "0", "cpu_team": "0",
                    "home_won": "false", "inning": "2", "skill_level": "1",
                    "arena_line_score": "0,0|3,0", "pog": "Machado", "complete": "false",
                    "arena_player_stats": "raw_stats_sample",
                },
                {},
            )

            real_box = json.dumps([
                {"team": {
                    "player_id": 10001, "team_id": 10001, "team_name": "Holys",
                    "batting_stats": [
                        {"player_name": "Tulowitzki, SS", "ab": 1, "r": 0, "h": 0, "rbi": 0, "bb": 0, "so": 0, "hr": 0, "sb": 0},
                        {"player_name": "Duda, 1B", "ab": 1, "r": 0, "h": 0, "rbi": 0, "bb": 0, "so": 1, "hr": 0, "sb": 0},
                        {"player_name": "Kipnis, 2B", "ab": 1, "r": 0, "h": 0, "rbi": 0, "bb": 0, "so": 0, "hr": 0, "sb": 0},
                    ],
                    "pitching_stats": [
                        {"player_name": "T. Matzek (L)", "ip": 1.0, "r": 3, "h": 3, "er": 3, "bb": 1, "so": 1, "win": 0, "loss": 1, "save": 0},
                    ],
                }},
                {"team": {
                    "player_id": 0, "team_id": 0, "team_name": "Orioles",
                    "batting_stats": [
                        {"player_name": "Machado, 3B", "ab": 1, "r": 1, "h": 1, "rbi": 2, "bb": 0, "so": 0, "hr": 0, "sb": 0},
                        {"player_name": "Pearce, RF", "ab": 1, "r": 0, "h": 1, "rbi": 0, "bb": 0, "so": 0, "hr": 0, "sb": 0},
                    ],
                    "pitching_stats": [
                        {"player_name": "C. Tillman (W)", "ip": 1.0, "r": 0, "h": 0, "er": 0, "bb": 0, "so": 1, "win": 1, "loss": 0, "save": 0},
                    ],
                }},
            ])
            router.dispatch("game_log.create", {"game_id": gid, "log_data": "Inning 2", "boxscore": real_box}, {})

            self.assertEqual(prof.data["inventory"]["3897"]["season_2015"]["ab"], 1)
            self.assertEqual(prof.data["inventory"]["14452"]["season_2015"]["ab"], 1)
            self.assertEqual(prof.data["inventory"]["14452"]["season_2015"]["so"], 1)
            self.assertEqual(prof.data["inventory"]["14581"]["season_2015"]["ab"], 1)
            ms = prof.data["inventory"]["15512"]["season_2015"]
            self.assertEqual((ms["ip"], ms["er"], ms["l"], ms["so"], ms["era"]), ("1.0", 3, 1, 1, "27.00"))
            self.assertEqual(prof.data["game_logs"][gid]["arena_player_stats"], "raw_stats_sample")

            summ = parse_xml(router.dispatch("arena_game.summary", {"id": gid}, {})[0]).find("./response/arena_game_summary")
            wp = summ.find("./winning_pitcher")
            self.assertEqual((wp.attrib["first_name"], wp.attrib["last_name"]), ("Chris", "Tillman"))
            self.assertEqual((wp.attrib["stat1_val"], wp.attrib["stat4_val"]), ("1.0", "1"))
            lp = summ.find("./losing_pitcher")
            self.assertEqual((lp.attrib["first_name"], lp.attrib["last_name"]), ("Tyler", "Matzek"))
            self.assertEqual((lp.attrib["stat1_val"], lp.attrib["stat3_val"], lp.attrib["stat4_val"]), ("1.0", "3", "1"))
            potg = summ.find("./potg")
            if roster:
                self.assertEqual((potg.attrib["first_name"], potg.attrib["last_name"]), ("Manny", "Machado"))
            else:
                self.assertEqual((potg.attrib["first_name"], potg.attrib["last_name"]), ("", "Machado"))

            # Verify backfill migration recovers stats when a legacy run had player_stats_applied=True & 0 matches
            for cid in ("3897", "14452", "14581", "15512"):
                prof.data["inventory"][cid].pop("season_2015", None)
            prof.data["games"][-1]["player_stats_applied"] = True
            prof.save()
            reloaded = LocalProfile.from_name(tmp, "real_100014", online_id="PS3Player", roster_players=roster)
            self.assertEqual(reloaded.data["inventory"]["14452"]["season_2015"]["so"], 1)
            self.assertEqual(reloaded.data["inventory"]["15512"]["season_2015"]["l"], 1)

    def test_step3_dd_player_equipment_bonuses_appearances_and_player_xml(self):
        from dd import load_catalog_items

        content_dir = Path(__file__).resolve().parent / "content"
        item_xml = content_dir / "item_data.xml"
        catalog = load_catalog_items(content_dir) if item_xml.is_file() else [
            {"id": 10000, "item_id": 10000, "type_id": 2, "name": "MLB Authentic Cut Maple", "slot_type_id": 0, "rarity_id": 3, "bonuses": [[3, 4], [1, 4]], "quantity": 1},
            {"id": 10003, "item_id": 10003, "type_id": 2, "name": "Pro Flare", "slot_type_id": 2, "rarity_id": 4, "bonuses": [[17, 14], [22, 7]], "quantity": 1},
            {"id": 10009, "item_id": 10009, "type_id": 2, "name": "Advanced Pro Elite", "slot_type_id": 3, "rarity_id": 4, "bonuses": [[12, 7], [18, 10], [24, 15]], "quantity": 1},
        ]

        with tempfile.TemporaryDirectory() as tmp:
            httpd, state = create_server(
                port=0,
                fls_port=0,
                profile_dir=tmp,
                profile_name="step3_dd",
                online_id="Step3User",
                stubs=1000,
                roster_source=content_dir if item_xml.is_file() else None,
            )
            if not item_xml.is_file():
                state.router.catalog_items = catalog
            port = httpd.server_address[1]
            prof = state.profile
            prof.data["team"]["created"] = True
            prof.save()
            router = state.router
            t = threading.Thread(target=httpd.serve_forever, daemon=True)
            t.start()
            try:
                base = f"http://127.0.0.1:{port}"
                # Before creating DD player, player.xml returns total=0
                with urllib.request.urlopen(f"{base}/arena_teams_data/10001/player.xml", timeout=5) as resp:
                    root = parse_xml(resp.read())
                    self.assertEqual(root.find("./response/arena_players").attrib["total"], "0")

                # 1. Create DD player with real PS3 params (including pitch_1_type..pitch_5_type)
                router.dispatch("arena_player.create_dd_player", {
                    "first_name": "Alex", "last_name": "Mercer",
                    "first_name_id": "12", "last_name_id": "34",
                    "position": "CF", "bat_hand": "2", "throw_hand": "1",
                    "age": "23", "jersey_number": "27",
                    "height": "75", "weight": "215", "skin_tone": "4",
                    "pitch_1_type": "0", "pitch_2_type": "3", "pitch_3_type": "4",
                    "pitch_4_type": "6", "pitch_5_type": "8",
                }, {})
                dd_p = prof.data["dd_player"]
                self.assertEqual(dd_p["id"], 99001)
                self.assertEqual(dd_p["roster_player_id"], -1)
                self.assertEqual((dd_p["position"], dd_p["bats"], dd_p["throws"]), ("CF", "S", "L"))
                self.assertEqual((dd_p["height"], dd_p["weight"], dd_p["skin_tone"], dd_p["jersey_number"]), (75, 215, 4, 27))
                self.assertEqual(dd_p["pitch_types"], [0, 3, 4, 6, 8])

                # Ensure arena_team.view exposes roster_player_id="-1" and pitches
                tv_root = parse_xml(router.dispatch("arena_team.view", {"player_id": "10001"}, {})[0])
                tv_dd = next(
                    el for el in tv_root.findall("./response/arena_players/arena_player")
                    if el.attrib["id"] == "99001"
                )
                self.assertEqual(tv_dd.attrib["roster_player_id"], "-1")
                self.assertEqual(tv_dd.attrib["pitch_type_1"], "0")
                self.assertEqual(tv_dd.attrib["pitch_type_3"], "4")
                self.assertEqual(tv_dd.attrib["pitch_type_5"], "8")

                # arena_team.view_player with sentinel roster_player_id=-1 resolves DD player
                vp_dd = parse_xml(
                    router.dispatch("arena_team.view_player", {"roster_player_id": "-1"}, {})[0]
                ).find("./response/arena_player")
                self.assertEqual(vp_dd.attrib["id"], "99001")
                self.assertEqual(vp_dd.attrib["roster_player_id"], "-1")

                # DD tab in My Squad emits roster_player_id=-1 and all positions 0..8
                dd_tab = parse_xml(
                    router.dispatch("arena_squad.view_inventory", {"filter_pos_name": "DD"}, {})[0]
                ).find("./response/arena_cards/arena_card")
                self.assertEqual(dd_tab.attrib["id"], "99001")
                self.assertEqual(dd_tab.attrib["roster_player_id"], "-1")
                self.assertEqual(dd_tab.attrib["all_positions"], "0,1,2,3,4,5,6,7,8")

                # Assign works with both 99001 and sentinel -1
                router.dispatch("arena_squad.assign_player", {"type": "bench", "slot": "0", "roster_id": "-1"}, {})
                self.assertEqual(prof.data["squad"]["bench"][0], 99001)
                router.dispatch("arena_squad.assign_player", {"type": "bench", "slot": "0", "roster_id": "99001"}, {})
                self.assertEqual(prof.data["squad"]["bench"][0], 99001)

                # Update appearances with id="-1", JSON arena_player_appearances, anim_*, and pitch_type_1
                router.dispatch("arena_player.update_appearances", {
                    "id": "-1",
                    "jersey_number": "42",
                    "bats": "L",
                    "anim_walkup": "12",
                    "pitch_type_1": "2",
                    "arena_player_appearances": '{"player":{"head_shape":3,"hair_style":7}}',
                }, {})
                reloaded = LocalProfile.from_name(tmp, "step3_dd")
                self.assertEqual(reloaded.data["dd_player"]["jersey_number"], 42)
                self.assertEqual(reloaded.data["dd_player"]["bats"], "L")
                self.assertEqual(reloaded.data["dd_player"]["anim_walkup"], 12)
                self.assertEqual(reloaded.data["dd_player"]["pitch_types"][0], 2)
                self.assertEqual(reloaded.data["dd_player"]["appearance_dict"], {"head_shape": 3, "hair_style": 7})

                tv_app_root = parse_xml(router.dispatch("arena_team.view", {"player_id": "10001"}, {})[0])
                tv_ap = tv_app_root.find("./response/arena_players")
                self.assertEqual(tv_ap.attrib["appearance_names"], "head_shape|hair_style")
                tv_dd2 = next(el for el in tv_ap.findall("./arena_player") if el.attrib["id"] == "99001")
                self.assertEqual(tv_dd2.attrib["player_appearances"], "3|7")
                self.assertEqual(tv_dd2.attrib["anim_walkup"], "12")
                self.assertEqual(tv_dd2.attrib["pitch_type_1"], "2")

                # 2. Feed via card_ids AND players consumes non-squad cards & protects squad cards
                squad_cid = str(prof.data["squad"]["lineup"][0])
                prof.data["inventory"]["77701"] = {"id": 77701, "roster_player_id": 77701, "first_name": "Fodder", "last_name": "One", "position": "1B", "ovr": 75, "sell_price": 100, "quantity": 1}
                prof.data["inventory"]["77702"] = {"id": 77702, "roster_player_id": 77702, "first_name": "Fodder", "last_name": "Two", "position": "RF", "ovr": 85, "sell_price": 300, "quantity": 1}
                prof.save()
                base_ovr_before = int(prof.data["dd_player"]["base_attrs"]["ovr"])
                router.dispatch("arena_player.feed", {"card_ids": f"77701,{squad_cid}"}, {})
                self.assertNotIn("77701", prof.data["inventory"])
                self.assertIn(squad_cid, prof.data["inventory"])
                self.assertGreater(int(prof.data["dd_player"]["base_attrs"]["ovr"]), base_ovr_before)

                base_ovr_mid = int(prof.data["dd_player"]["base_attrs"]["ovr"])
                router.dispatch("arena_player.feed", {"players": "77702"}, {})
                self.assertNotIn("77702", prof.data["inventory"])
                self.assertGreater(int(prof.data["dd_player"]["base_attrs"]["ovr"]), base_ovr_mid)

                # Snapshot exact base attrs before equipping gear
                snap = dict(prof.data["dd_player"]["base_attrs"])

                # 3. Verify inventory.view returns full item_data.xml metadata tables + catalog Equipment/Partnerships
                prof.data.setdefault("items", {})["10000"] = dict(next(it for it in catalog if int(it["id"]) == 10000), quantity=2)
                prof.save()
                inv_sync_resp = parse_xml(router.dispatch("inventory.view", {}, {})[0]).find("./response")
                for meta_tag in ("brands", "rarities", "slot_types", "specials", "attribute_types", "partnership_bonuses"):
                    self.assertIsNotNone(inv_sync_resp.find(f"./{meta_tag}"), f"missing {meta_tag}")
                inv_items_by_id = {
                    el.attrib["id"]: el.attrib
                    for el in inv_sync_resp.findall("./items/item")
                    if el.attrib.get("type_id") in ("2", "3")
                }
                self.assertIn("10000", inv_items_by_id)
                self.assertEqual(inv_items_by_id["10000"]["quantity"], "2")
                self.assertEqual(inv_items_by_id["10000"]["slot_type_id"], "0")
                self.assertIn("brand_id", inv_items_by_id["10000"])
                self.assertIn("style_name", inv_items_by_id["10000"])
                self.assertEqual(inv_items_by_id["10000"]["attribute_0_id"], "3")
                self.assertEqual(inv_items_by_id["10000"]["attribute_0_value"], "4")
                self.assertIn("10003", inv_items_by_id)
                self.assertEqual(inv_items_by_id["10003"]["quantity"], "0")

                # 4. Equip real item_data.xml items (0-based slot 0..4 + auto-slot from slot_type_id)
                router.dispatch("arena_player.equip_item", {"slot": "0", "item_id": "10000"}, {})  # Bat (slot 0 -> item_id_1): +4 CON, +4 PWR
                router.dispatch("arena_player.equip_item", {"slot": "2", "item_id": "10003"}, {})  # Glove (slot 2 -> item_id_3): +14 FLD, +7 H/9
                eq_resp = parse_xml(router.dispatch("arena_player.equip_item", {"item_id": "10009"}, {})[0]).find("./response/items")  # Cleats (slot_type=3 -> item_id_4): +7 SPD, +10 REA, +15 K/9
                self.assertEqual(eq_resp.attrib["item_id_1"], "10000")
                self.assertEqual(eq_resp.attrib["item_id_3"], "10003")
                self.assertEqual(eq_resp.attrib["item_id_4"], "10009")

                dd_eff = prof.data["dd_player"]
                self.assertEqual(dd_eff["contact_left"], min(99, snap["contact_left"] + 4))
                self.assertEqual(dd_eff["power_right"], min(99, snap["power_right"] + 4))
                self.assertEqual(dd_eff["fielding_ability"], min(99, snap["fielding_ability"] + 14))
                self.assertEqual(dd_eff["speed"], min(99, snap["speed"] + 7))
                self.assertEqual(dd_eff["reaction_time"], min(99, snap["reaction_time"] + 10))
                self.assertGreater(dd_eff["ovr"], snap["ovr"])

                # Verify view_card exposes boosted attrs
                vc = parse_xml(router.dispatch("arena_player.view_card", {"id": "99001"}, {})[0]).find("./response/player")
                self.assertEqual(int(vc.attrib["fielding_ability"]), dd_eff["fielding_ability"])

                # 4. /arena_teams_data/10001/player.xml and /player.xml return DD player (< 8192B), 20001 returns total=0
                for ppath in ("/arena_teams_data/10001/player.xml", "/player.xml"):
                    with urllib.request.urlopen(f"{base}{ppath}", timeout=5) as resp:
                        raw = resp.read()
                        self.assertLess(len(raw), 8192)
                        ap_el = parse_xml(raw).find("./response/arena_players")
                        self.assertEqual(ap_el.attrib["total"], "1")
                        self.assertEqual(ap_el.attrib["appearance_names"], "head_shape|hair_style")
                        dp_el = ap_el.find("./arena_player")
                        self.assertEqual(dp_el.attrib["id"], "99001")
                        self.assertEqual(dp_el.attrib["roster_player_id"], "-1")
                        self.assertEqual(dp_el.attrib["player_appearances"], "3|7")
                        self.assertEqual(dp_el.attrib["anim_walkup"], "12")
                        self.assertEqual(dp_el.attrib["pitch_type_1"], "2")
                with urllib.request.urlopen(f"{base}/arena_teams_data/20001/player.xml", timeout=5) as resp:
                    self.assertEqual(parse_xml(resp.read()).find("./response/arena_players").attrib["total"], "0")

                # Unequip all (0-based slots 0, 2, 3) restores exact base_attrs with zero drift
                router.dispatch("arena_player.unequip_item", {"slot": "0"}, {})
                router.dispatch("arena_player.unequip_item", {"slot": "2"}, {})
                ueq_last = parse_xml(router.dispatch("arena_player.unequip_item", {"slot": "3"}, {})[0]).find("./response/items")
                self.assertEqual(ueq_last.attrib["item_id_1"], "0")
                self.assertEqual(ueq_last.attrib["item_id_3"], "0")
                self.assertEqual(ueq_last.attrib["item_id_4"], "0")
                dd_restored = prof.data["dd_player"]
                for attr in ("ovr", "contact_left", "power_right", "fielding_ability", "speed", "reaction_time"):
                    self.assertEqual(dd_restored[attr], snap[attr])

                # 5. arena_player.release removes non-squad card & pays Stubs, protects squad & DD player
                prof.data["inventory"]["77703"] = {"id": 77703, "roster_player_id": 77703, "first_name": "Bench", "last_name": "Guy", "position": "2B", "ovr": 70, "sell_price": 125, "quantity": 1}
                prof.save()
                stubs_before = prof.stubs
                router.dispatch("arena_player.release", {"id": "77703"}, {})
                self.assertNotIn("77703", prof.data["inventory"])
                self.assertEqual(prof.stubs, stubs_before + 125)
                # Protected
                router.dispatch("arena_player.release", {"id": squad_cid}, {})
                router.dispatch("arena_player.release", {"id": "99001"}, {})
                self.assertIn(squad_cid, prof.data["inventory"])
                self.assertIn("99001", prof.data["inventory"])
            finally:
                httpd.shutdown()
                httpd.server_close()
                state.fls_server.shutdown()

    def test_dd_player_pool_cap_and_legacy_migration(self):
        with tempfile.TemporaryDirectory() as tmp:
            # Seed a legacy profile where dd_player had roster_player_id=99001 and 160 inventory cards
            seed = LocalProfile.from_name(tmp, "legacy_dd")
            seed.data["team"]["created"] = True
            legacy_dd = {
                "id": 99001,
                "roster_player_id": 99001,
                "first_name": "Kelvin",
                "last_name": "Quida",
                "position": "SS",
                "ovr": 70,
                "is_dd_player": True,
                "is_pitcher": 0,
            }
            seed.data["dd_player"] = legacy_dd
            seed.data["inventory"]["99001"] = dict(legacy_dd)
            for i in range(160):
                cid = 80000 + i
                seed.data["inventory"][str(cid)] = {
                    "id": cid,
                    "roster_player_id": cid,
                    "first_name": f"Extra{i}",
                    "last_name": "Card",
                    "position": "1B",
                    "ovr": 65,
                    "quantity": 1,
                }
            seed.save()

            # Reload triggers _migrate_legacy_data
            migrated = LocalProfile.from_name(tmp, "legacy_dd")
            self.assertEqual(migrated.data["dd_player"]["roster_player_id"], -1)
            self.assertEqual(migrated.data["inventory"]["99001"]["roster_player_id"], -1)
            self.assertEqual(len(migrated.data["dd_player"]["pitch_types"]), 5)

            router = Router(migrated, RosterStore(), 10215)
            ap = parse_xml(
                router.dispatch("arena_team.view", {"player_id": "10001"}, {})[0]
            ).find("./response/arena_players")
            players = ap.findall("./arena_player")
            self.assertLessEqual(int(ap.attrib["total"]), 64)
            self.assertEqual(len(players), int(ap.attrib["total"]))
            active = [p for p in players if p.attrib["is_active"] == "true"]
            self.assertEqual(len(active), 25)
            dd_matches = [p for p in players if p.attrib["roster_player_id"] == "-1"]
            self.assertEqual(len(dd_matches), 1)
            self.assertEqual(dd_matches[0].attrib["id"], "99001")

    def test_step4_daily_login_rewards_and_pitcher_rotation_energy(self):
        with tempfile.TemporaryDirectory() as tmp:
            prof = LocalProfile.from_name(tmp, "step4_test", online_id="Step4User")
            prof.data["team"]["created"] = True
            prof.save()
            router = Router(prof, RosterStore(), 10215)

            # 1. Daily Login 9-day cycle via mlb_login.check_daily
            inv_before = len(prof.data["inventory"])
            packs_before = next(p["quantity"] for p in prof.data["packs"] if int(p["id"]) == 10081)

            r1 = parse_xml(router.dispatch("mlb_login.check_daily", {}, {})[0]).find("./response")
            ld1 = r1.find("./login_data")
            self.assertEqual(ld1.attrib["is_first_login"], "false")
            self.assertEqual(ld1.attrib["is_daily_login"], "true")
            self.assertEqual(ld1.attrib["stamps"], "1")
            items1 = r1.findall("./items/item")
            self.assertEqual(len(items1), 1)
            self.assertEqual(items1[0].attrib["type_id"], "0")
            self.assertEqual(len(prof.data["inventory"]), inv_before + 1)

            # Same-day repeat call does NOT grant duplicate reward
            r1_dup = parse_xml(router.dispatch("mlb_login.check_daily", {}, {})[0]).find("./response")
            self.assertEqual(r1_dup.find("./login_data").attrib["is_daily_login"], "false")
            self.assertEqual(r1_dup.find("./login_data").attrib["stamps"], "1")
            self.assertEqual(r1_dup.find("./items").attrib["count"], "0")
            self.assertEqual(len(prof.data["inventory"]), inv_before + 1)

            # Advance days 2..8
            for day in range(2, 9):
                prof.data["daily_login"]["last_claim_date"] = f"2026-01-{day:02d}"
                prof.save()
                rd = parse_xml(router.dispatch("mlb_login.check_daily", {}, {})[0]).find("./response")
                self.assertEqual(rd.find("./login_data").attrib["is_daily_login"], "true")
                self.assertEqual(rd.find("./login_data").attrib["stamps"], str(day))
                self.assertEqual(rd.find("./items").attrib["count"], "1")

            # Day 9 grants 1 card + 1 Standard Pack (10081)
            prof.data["daily_login"]["last_claim_date"] = "2026-01-09"
            prof.save()
            r9 = parse_xml(router.dispatch("mlb_login.check_daily", {}, {})[0]).find("./response")
            self.assertEqual(r9.find("./login_data").attrib["stamps"], "9")
            items9 = r9.findall("./items/item")
            self.assertEqual(len(items9), 2)
            self.assertEqual({el.attrib["type_id"] for el in items9}, {"0", "4"})
            packs_after = next(p["quantity"] for p in prof.data["packs"] if int(p["id"]) == 10081)
            self.assertEqual(packs_after, packs_before + 1)

            # Day 10 wraps cleanly back to stamp 1
            prof.data["daily_login"]["last_claim_date"] = "2026-01-10"
            prof.save()
            r10 = parse_xml(router.dispatch("mlb_login.check_daily", {}, {})[0]).find("./response")
            self.assertEqual(r10.find("./login_data").attrib["stamps"], "1")

            # 2. inventory.check_for_rewards drains pending_rewards queue once
            empty_chk = parse_xml(router.dispatch("inventory.check_for_rewards", {}, {})[0]).find("./response/items")
            self.assertEqual(empty_chk.attrib["count"], "0")
            prof.data["pending_rewards"] = [
                {"id": 10081, "item_id": 10081, "type_id": 4, "name": "Standard Pack", "quantity": 1, "texture_name": "15_Standardpack", "description": "Bonus pack"},
            ]
            prof.save()
            chk = parse_xml(router.dispatch("inventory.check_for_rewards", {}, {})[0]).find("./response/items")
            self.assertEqual(chk.attrib["count"], "1")
            self.assertEqual(chk.find("./item").attrib["type_id"], "4")
            self.assertEqual(next(p["quantity"] for p in prof.data["packs"] if int(p["id"]) == 10081), packs_before + 2)
            chk2 = parse_xml(router.dispatch("inventory.check_for_rewards", {}, {})[0]).find("./response/items")
            self.assertEqual(chk2.attrib["count"], "0")

            # 3. pitcher_rotation_energy.view & .update (exact Sony keys incl. releiver_slot_1..7)
            pe_init = parse_xml(router.dispatch("pitcher_rotation_energy.view", {}, {})[0]).find("./response/pitcher_rotation")
            self.assertIsNotNone(pe_init)
            for i in range(1, 6):
                self.assertEqual(pe_init.attrib[f"sp_slot_{i}"], "100")
            for i in range(1, 8):
                self.assertEqual(pe_init.attrib[f"releiver_slot_{i}"], "100")
            self.assertEqual(pe_init.attrib["closer_slot_1"], "100")

            pe_upd = parse_xml(router.dispatch("pitcher_rotation_energy.update", {
                "energy[sp_slot_1]": "42",
                "energy[releiver_slot_2]": "65",
                "energy[closer_slot_1]": "55",
            }, {})[0]).find("./response/pitcher_rotation")
            self.assertEqual(pe_upd.attrib["sp_slot_1"], "42")
            self.assertEqual(pe_upd.attrib["releiver_slot_2"], "65")
            self.assertEqual(pe_upd.attrib["closer_slot_1"], "55")

            # Reload persists & reflects in arena_team.view <arena_player energy="..."/>
            reloaded = LocalProfile.from_name(tmp, "step4_test")
            router2 = Router(reloaded, RosterStore(), 10215)
            tv_map = {
                el.attrib["id"]: el.attrib
                for el in parse_xml(router2.dispatch("arena_team.view", {"player_id": "10001"}, {})[0]).findall("./response/arena_players/arena_player")
            }
            sp1_id = str(reloaded.data["squad"]["starters"][0])
            rp2_id = str(reloaded.data["squad"]["relief"][1])
            cp_id = str(reloaded.data["squad"]["relief"][6])
            self.assertEqual(tv_map[sp1_id]["energy"], "42")
            self.assertEqual(tv_map[rp2_id]["energy"], "65")
            self.assertEqual(tv_map[cp_id]["energy"], "55")

            # Settling a subsequent game recovers fatigued pitchers by +20 (capped at 100)
            g_raw, _ = router2.dispatch("game_player.create_game_and_join_server_cpu", {
                "game[host_player_id]": "10001", "game[host_team_id]": "10001",
                "game[remote_player_id]": "20001", "game[remote_team_id]": "20001",
            }, {})
            gid = parse_xml(g_raw).find("./response/game").attrib["id"]
            router2.dispatch("game_player.post_stats", {
                "game_id": gid, "stats[b_runs]": "4", "stats[opp_b_runs]": "1",
                "stats[is_complete]": "true", "stats[innings_played]": "9",
            }, {})
            pe_after = parse_xml(router2.dispatch("pitcher_rotation_energy.view", {}, {})[0]).find("./response/pitcher_rotation")
            self.assertEqual(pe_after.attrib["sp_slot_1"], "62")
            self.assertEqual(pe_after.attrib["releiver_slot_2"], "85")
            self.assertEqual(pe_after.attrib["closer_slot_1"], "75")

    def test_step5_legends_collections_market_fill_and_66_stadiums(self):
        import time
        from rosters import MLB15_TEAM_LEGENDS

        content_dir = Path(__file__).resolve().parent / "content"
        zip_path = content_dir / "live_roster.zip"
        item_xml = content_dir / "item_data.xml"
        rosters = RosterStore(content_dir) if zip_path.is_file() else RosterStore()
        roster = rosters.load_players() if zip_path.is_file() else None

        with tempfile.TemporaryDirectory() as tmp:
            prof = LocalProfile.from_name(tmp, "step5_test", online_id="PS3Player", roster_players=roster, stubs=10000)
            prof.data["team"]["created"] = True
            prof.save()
            router = Router(prof, rosters, 10215)

            # 1. Authentic 30 MLB 15 Legends & zero Team-32 Free Agent false positives
            if roster:
                legends = [p for p in roster if p.get("i_am_legend")]
                self.assertEqual(len(legends), 30)
                legend_ids = {int(p["roster_player_id"]) for p in legends}
                self.assertEqual(legend_ids, set(MLB15_TEAM_LEGENDS.values()))
                for p in legends:
                    self.assertEqual(int(p["rarity_id"]), 5)
                    self.assertEqual(int(p["team_id"]), 33)
                by_id = {int(p["roster_player_id"]): p for p in roster}
                for fake_fa_id in (14845, 3596):  # Juan Oviedo, Rich Hill (team 32)
                    if fake_fa_id in by_id:
                        self.assertFalse(by_id[fake_fa_id]["i_am_legend"])
                for overflow_id, expected_orig in ((3056, 7), (9024, 28), (15646, 17), (656, 12), (152, 26)):
                    self.assertTrue(by_id[overflow_id]["i_am_legend"])
                    self.assertEqual(int(by_id[overflow_id]["original_team_id"]), expected_orig)

                mv_leg = parse_xml(
                    router.dispatch("marketplace.view", {"page": "1", "main_filter": "LEGEND"}, {})[0]
                ).findall("./response/items/item")
                self.assertEqual(len(mv_leg), 20)
                for item in mv_leg:
                    self.assertEqual(item.attrib["i_am_legend"], "true")
                    self.assertEqual(item.attrib["rarity_id"], "5")

                # 2. Collections calculate & authentic franchise rewards + +5% Stubs bonus
                for team_abbr, exp_id, exp_color in (
                    ("BAL", "3076", "0"),
                    ("BOS", "3794", "1"),
                    ("DET", "3056", "7"),
                    ("PHI", "3078", "19"),
                    ("CHC", "3037", "20"),
                ):
                    col_root = parse_xml(
                        router.dispatch("arena_collection.view", {"filter_team_name": team_abbr}, {})[0]
                    ).find("./response")
                    rc = col_root.find("./reward_card")
                    self.assertEqual(rc.attrib["roster_player_id"], exp_id)
                    self.assertEqual(rc.attrib["i_am_legend"], "true")
                    self.assertEqual(rc.attrib["legend"], "1")
                    self.assertEqual(rc.attrib["rarity_id"], "5")
                    self.assertEqual(rc.attrib["mlb_team_color"], exp_color)
                    for ac in col_root.findall("./arena_cards/arena_card"):
                        if ac.attrib.get("i_am_legend") != "true":
                            self.assertEqual(ac.attrib["legend"], "0")

                prof.data["inventory"] = {}
                det_pool = [p for p in roster if int(p.get("mlb_team_id", -1)) == 7]
                for p in det_pool[:5]:
                    prof.data["inventory"][str(p["id"])] = {**dict(p), "quantity": 1}
                prof.save()
                calc = parse_xml(router.dispatch("arena_collection.calculate", {}, {})[0]).find("./response/collections")
                self.assertEqual(calc.attrib["count"], "30")
                self.assertEqual(calc.attrib["eligible"], "1")
                self.assertEqual(calc.attrib["claimed"], "0")
                self.assertEqual(calc.attrib["bonus_pct"], "0")
                det_row = next(c for c in calc.findall("./collection") if c.attrib["abbr"] == "DET")
                self.assertEqual(det_row.attrib["can_reward"], "true")
                self.assertEqual(det_row.attrib["reward_id"], "3056")
                rm_det = parse_xml(
                    router.dispatch("arena_collection.reward_me", {"filter_team_name": "DET"}, {})[0]
                ).find("./response/collections")
                self.assertEqual(rm_det.attrib["reward"], "1")
                self.assertEqual(rm_det.attrib["bonus_pct"], "5")
                self.assertIn("3056", prof.data["inventory"])
                rm_det_card = rm_det.find("./reward_card")
                self.assertEqual(rm_det_card.attrib["legend"], "1")
                self.assertEqual(rm_det_card.attrib["mlb_team_color"], "7")

                # Claimed Legend emits legend="1" & franchise mlb_team_color in inventory/squad endpoints
                inv_items = parse_xml(
                    router.dispatch("inventory.view", {}, {})[0]
                ).findall("./response/items/item")
                inv_det = next(it for it in inv_items if it.attrib.get("id") == "3056")
                self.assertEqual(inv_det.attrib["legend"], "1")
                self.assertEqual(inv_det.attrib["mlb_team_color"], "7")

                sq_inv = parse_xml(
                    router.dispatch("arena_squad.view_inventory", {"filter_pos_name": "RF"}, {})[0]
                ).findall("./response/arena_cards/arena_card")
                sq_inv_det = next(c for c in sq_inv if c.attrib.get("id") == "3056")
                self.assertEqual(sq_inv_det.attrib["legend"], "1")
                self.assertEqual(sq_inv_det.attrib["mlb_team_color"], "7")

                prof.data.setdefault("squad", {})["lineup"] = [3056]
                prof.save()
                sq_lineup = parse_xml(
                    router.dispatch("arena_squad.view_lineup", {}, {})[0]
                ).findall("./response/arena_lineups/lineup/position")
                sq_lineup_det = next(p for p in sq_lineup if p.attrib.get("id") == "3056")
                self.assertEqual(sq_lineup_det.attrib["legend"], "1")
                self.assertEqual(sq_lineup_det.attrib["mlb_team_color"], "7")

                rm_det2 = parse_xml(
                    router.dispatch("arena_collection.reward_me", {"filter_team_name": "DET"}, {})[0]
                ).find("./response/collections")
                self.assertEqual(rm_det2.attrib["reward"], "0")

            # 3. Offline Marketplace order-fill simulation (buy & sell)
            mv_all = parse_xml(
                router.dispatch("marketplace.view", {"page": "1", "main_filter": "MLB_PLAYER"}, {})[0]
            ).findall("./response/items/item")
            target = mv_all[-1]
            lid = target.attrib["id"]
            if int(target.attrib["buy_now"]) > 3000:
                mv_last = parse_xml(
                    router.dispatch("marketplace.view", {"page": "999", "main_filter": "MLB_PLAYER"}, {})[0]
                ).findall("./response/items/item")
                target = mv_last[0]
                lid = target.attrib["id"]
            buy_price = max(50, int(target.attrib["sell_now"]))
            prof.data["inventory"].pop(lid, None)
            prof.save()

            bo = parse_xml(router.dispatch("marketplace.submit_order", {
                "listing_id": lid, "is_instant": "false", "is_sell": "false", "price": str(buy_price), "quantity": "1",
            }, {})[0]).find("./response/order")
            self.assertGreater(int(bo.attrib["id"]), 0)
            my_now = parse_xml(router.dispatch("marketplace.view_my_orders", {}, {})[0]).findall("./response/orders/order")
            self.assertEqual(len(my_now), 1)
            self.assertNotIn(lid, prof.data["inventory"])

            # Backdate buy order past fill_after_sec and verify auto-settlement
            prof.data["market_orders"][0]["created_epoch"] = time.time() - 999
            prof.save()
            my_after = parse_xml(router.dispatch("marketplace.view_my_orders", {}, {})[0]).findall("./response/orders/order")
            self.assertEqual(len(my_after), 0)
            self.assertIn(lid, prof.data["inventory"])
            mv_flag = parse_xml(
                router.dispatch("marketplace.view", {"page": "1", "main_filter": "MLB_PLAYER"}, {})[0]
            ).find("./response/items")
            self.assertEqual(mv_flag.attrib["has_newly_completed_orders"], "1")

            # Custom sell order -> auto-settlement pays Stubs minus 10% tax
            stubs_before_sell = prof.stubs
            sell_price = 200
            expected_payout = max(1, int(round(sell_price * 0.90)))
            so = parse_xml(router.dispatch("marketplace.submit_order", {
                "listing_id": lid, "is_instant": "false", "is_sell": "true", "price": str(sell_price), "quantity": "1",
            }, {})[0]).find("./response/order")
            self.assertGreater(int(so.attrib["id"]), 0)
            self.assertNotIn(lid, prof.data["inventory"])
            prof.data["market_orders"][0]["created_epoch"] = time.time() - 999
            prof.save()
            comp_orders = parse_xml(
                router.dispatch("marketplace.view_completed_orders", {"page": "1"}, {})[0]
            ).findall("./response/orders/order")
            self.assertGreaterEqual(len(comp_orders), 2)
            self.assertEqual(prof.stubs, stubs_before_sell + expected_payout)
            self.assertFalse(prof.data.get("market_has_new_completed"))

            # 4. Real 66 stadiums from item_data.xml
            if item_xml.is_file():
                vs = parse_xml(router.dispatch("arena_buy_stadiums.view_stadiums", {}, {})[0]).find("./response")
                vs_root = vs.find("./view_stadiums")
                self.assertEqual(vs_root.attrib["count"], "66")
                self.assertIsNotNone(vs_root.find("./page[@name='1']"))
                all_st = vs.findall("./stadiums/stadium")
                self.assertEqual(len(all_st), 66)
                by_type = {}
                for s in all_st:
                    st_t = s.attrib["stadium_type_id"]
                    by_type[st_t] = by_type.get(st_t, 0) + 1
                self.assertEqual(by_type, {"0": 30, "4": 10, "5": 26})

                # Buy locked MLB stadium (stadium_id=0, Oriole Park, 500 Stubs)
                stubs_before_st = prof.stubs
                bs_mlb = parse_xml(
                    router.dispatch("arena_buy_stadiums.buy_stadium", {"stadium_id": "0"}, {})[0]
                ).find("./response/stadium")
                self.assertEqual(bs_mlb.attrib["unlocked"], "1")
                self.assertEqual(bs_mlb.attrib["price"], "500")
                self.assertEqual(prof.stubs, stubs_before_st - 500)

                # Buy locked Classic stadium by catalog item_id (1500 Stubs)
                classic = next(s for s in all_st if s.attrib["stadium_type_id"] == "4" and s.attrib["unlocked"] == "0")
                classic_item_id = classic.attrib["item_id"]
                classic_sid = classic.attrib["stadium_id"]
                bs_cls = parse_xml(
                    router.dispatch("arena_buy_stadiums.buy_stadium", {"id": classic_item_id}, {})[0]
                ).find("./response/stadium")
                self.assertEqual(bs_cls.attrib["unlocked"], "1")
                self.assertEqual(bs_cls.attrib["stadium_id"], classic_sid)
                self.assertEqual(bs_cls.attrib["price"], "1500")

                # Insufficient Stubs check
                another_locked = next(s for s in all_st if s.attrib["stadium_id"] not in ("0", "1", "2", "3", classic_sid) and s.attrib["stadium_type_id"] == "4")
                prof.data["wallet"]["stubs"] = 100
                prof.save()
                bs_fail = parse_xml(
                    router.dispatch("arena_buy_stadiums.buy_stadium", {"stadium_id": another_locked.attrib["stadium_id"]}, {})[0]
                ).find("./response/stadium")
                self.assertEqual(bs_fail.attrib["unlocked"], "0")
                self.assertIn("error", bs_fail.attrib)

                # Buying a stadium via marketplace unlocks it in unlocked_stadiums
                prof.data["wallet"]["stubs"] = 5000
                prof.save()
                mkt_st = next(s for s in all_st if s.attrib["stadium_id"] not in ("0", "1", "2", "3", classic_sid, another_locked.attrib["stadium_id"]) and s.attrib["stadium_type_id"] == "5")
                mk_buy = parse_xml(router.dispatch("marketplace.submit_order", {
                    "listing_id": mkt_st.attrib["item_id"], "is_instant": "true", "is_sell": "false", "price": "150", "quantity": "1",
                }, {})[0]).find("./response/order")
                self.assertGreater(int(mk_buy.attrib["id"]), 0)

                unl = parse_xml(
                    router.dispatch("arena_buy_stadiums.unlocked_stadiums", {}, {})[0]
                ).findall("./response/stadiums/stadium")
                unl_ids = {s.attrib["id"] for s in unl}
                self.assertTrue({"0", classic_sid, mkt_st.attrib["stadium_id"]}.issubset(unl_ids))

    def test_watch_pid_endpoint_gating_and_shutdown(self):
        import subprocess
        import time

        # 1. Disabled by default (403)
        with tempfile.TemporaryDirectory() as tmp:
            httpd, _state = create_server(port=0, profile_dir=tmp, profile_name="watch_off")
            port = httpd.server_address[1]
            t = threading.Thread(target=httpd.serve_forever, daemon=True)
            t.start()
            try:
                with self.assertRaises(urllib.error.HTTPError) as ctx:
                    urllib.request.urlopen(f"http://127.0.0.1:{port}/_watch_pid?pid=12345", timeout=2)
                self.assertEqual(ctx.exception.code, 403)
            finally:
                httpd.shutdown()
                httpd.fls_server.shutdown()
                t.join(timeout=2)
                httpd.server_close()

        # 2. Enabled with allow_watch_pid=True shuts down cleanly when watched process exits
        with tempfile.TemporaryDirectory() as tmp:
            httpd, _state = create_server(port=0, profile_dir=tmp, profile_name="watch_on", allow_watch_pid=True)
            port = httpd.server_address[1]
            t = threading.Thread(target=httpd.serve_forever, daemon=True)
            t.start()
            proc = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(0.3)"])
            try:
                resp = urllib.request.urlopen(f"http://127.0.0.1:{port}/_watch_pid?pid={proc.pid}", timeout=2)
                self.assertEqual(resp.status, 200)
                body = resp.read().decode("ascii")
                self.assertIn(f"watching {proc.pid}", body)
                proc.wait(timeout=5)
                t.join(timeout=5)
                self.assertFalse(t.is_alive(), "Server should shut down after watched PID exits")
            finally:
                if proc.poll() is None:
                    proc.kill()
                if t.is_alive():
                    httpd.shutdown()
                    t.join(timeout=2)
                httpd.fls_server.shutdown()
                httpd.server_close()


if __name__ == "__main__":
    unittest.main()
