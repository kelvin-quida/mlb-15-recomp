"""Persistent local Diamond Dynasty state for MLB 15: The Show (BCUS00236).

Modeled on ChronoRixun's show20-pc/server/dd.py: one JSON file per --profile,
safe atomic saves, starter 25-man squad, pack opening, team/uniform/logo
editing, and CPU game settlement.
"""

import base64
import copy
import datetime
import hashlib
import json
import os
import random
import re
import uuid
from pathlib import Path

from xml_proto import bounded_int, elem, xml_text

PROFILE_NAME_RE = re.compile(r"^[A-Za-z0-9_-]{1,40}$")
TEAM_ID = 10001
DEFAULT_STUBS = 5000
DEFAULT_TICKETS = 100

GROUP_SIZES = {
    "lineup": 9,
    "bench": 5,
    "starters": 5,
    "relief": 7,
}

POSITIONS = ("P", "C", "1B", "2B", "3B", "SS", "LF", "CF", "RF", "DH")

# Minimal, copyright-clean synthetic starter cards (fictional names) so a fresh
# profile immediately has a valid 25+ player Diamond Dynasty roster.
def _make_card(card_id, first, last, pos, ovr, rarity=2, team_id=1, is_pitcher=False, role="SP"):
    base_hit = max(45, min(92, ovr - 5))
    base_pit = max(45, min(94, ovr - 2)) if is_pitcher else 25
    return {
        "id": card_id,
        "item_id": card_id,
        "roster_player_id": card_id,
        "name": f"{first} {last}",
        "first_name": first,
        "last_name": last,
        "position": pos,
        "display_position": role if is_pitcher else pos,
        "role": role if is_pitcher else "",
        "is_pitcher": 1 if is_pitcher else 0,
        "ovr": ovr,
        "rank": ovr,
        "rarity_id": rarity,
        "team_id": team_id,
        "bats": "R",
        "throws": "R",
        "contact_left": base_hit,
        "contact_right": base_hit + 2,
        "power_left": max(35, base_hit - 6),
        "power_right": max(35, base_hit - 4),
        "plate_vision": base_hit,
        "plate_discipline": base_hit - 2,
        "batting_clutch": base_hit,
        "speed": 72 if pos in ("CF", "SS", "2B", "LF", "RF") else 52,
        "fielding_ability": base_hit,
        "arm_strength": base_hit,
        "arm_accuracy": base_hit - 2,
        "reaction_time": base_hit,
        "stamina": 82 if role == "SP" else (35 if is_pitcher else 10),
        "pitching_clutch": base_pit,
        "hits_per_bf": base_pit,
        "hr_per_bf": base_pit,
        "k_per_bf": base_pit,
        "bb_per_bf": base_pit,
        "sell_price": 100 * rarity,
        "quantity": 1,
        "is_active": 0,
    }


def starter_cards():
    """Return a valid 26-card starter pool (9 starters, 5 bench, 5 SP, 7 RP/CP)."""
    cards = [
        # Lineup (9)
        _make_card(1001, "Alex", "Rivera", "C", 76, 2),
        _make_card(1002, "Marcus", "Cole", "1B", 79, 2),
        _make_card(1003, "Devon", "Brooks", "2B", 77, 2),
        _make_card(1004, "Rafael", "Vega", "3B", 80, 3),
        _make_card(1005, "Jalen", "Carter", "SS", 78, 2),
        _make_card(1006, "Tyler", "Hayes", "LF", 75, 2),
        _make_card(1007, "Kenji", "Sato", "CF", 81, 3),
        _make_card(1008, "Carlos", "Mendez", "RF", 77, 2),
        _make_card(1009, "Grant", "Miller", "DH", 74, 2),
        # Bench (5)
        _make_card(1010, "Sam", "Kowalski", "C", 70, 1),
        _make_card(1011, "Luis", "Navarro", "IF", 72, 1),
        _make_card(1012, "Noah", "Bennett", "1B", 71, 1),
        _make_card(1013, "Omar", "Ortiz", "OF", 73, 1),
        _make_card(1014, "Evan", "Foster", "OF", 71, 1),
        # Starting pitchers (5)
        _make_card(2001, "Caleb", "Turner", "P", 80, 3, is_pitcher=True, role="SP"),
        _make_card(2002, "Mateo", "Cruz", "P", 77, 2, is_pitcher=True, role="SP"),
        _make_card(2003, "Jordan", "Price", "P", 75, 2, is_pitcher=True, role="SP"),
        _make_card(2004, "Hiro", "Tanaka", "P", 74, 2, is_pitcher=True, role="SP"),
        _make_card(2005, "Ben", "Dawson", "P", 72, 1, is_pitcher=True, role="SP"),
        # Bullpen (7)
        _make_card(2006, "Derek", "Shaw", "P", 74, 2, is_pitcher=True, role="RP"),
        _make_card(2007, "Ivan", "Petrov", "P", 73, 1, is_pitcher=True, role="RP"),
        _make_card(2008, "Andre", "Lewis", "P", 72, 1, is_pitcher=True, role="RP"),
        _make_card(2009, "Chris", "Morgan", "P", 71, 1, is_pitcher=True, role="RP"),
        _make_card(2010, "Lucas", "Silva", "P", 71, 1, is_pitcher=True, role="RP"),
        _make_card(2011, "Owen", "Kelly", "P", 70, 1, is_pitcher=True, role="RP"),
        _make_card(2012, "Victor", "Reyes", "P", 78, 2, is_pitcher=True, role="CP"),
    ]
    return cards


def default_pack_pool(next_id):
    """Generate 6 fictional player cards for a local standard pack."""
    firsts = ("Leo", "Max", "Nico", "Troy", "Zane", "Reid", "Eli", "Gabe", "Hector", "Rico")
    lasts = ("Vargas", "Harper", "Keller", "Silva", "Boyd", "Stone", "Kim", "Ross", "Flynn", "Diaz")
    rng = random.SystemRandom()
    out = []
    for i in range(6):
        is_p = (i >= 4)
        ovr = rng.randint(68, 90)
        rarity = 4 if ovr >= 88 else (3 if ovr >= 80 else (2 if ovr >= 72 else 1))
        pos = "P" if is_p else rng.choice(POSITIONS[1:9])
        role = rng.choice(("SP", "RP", "CP")) if is_p else ""
        out.append(_make_card(
            next_id + i, rng.choice(firsts), rng.choice(lasts),
            pos, ovr, rarity=rarity, is_pitcher=is_p, role=role
        ))
    return out


def default_team():
    return {
        "id": TEAM_ID,
        "name": "Local Legends",
        "location": "Local",
        "abbreviation": "LOC",
        "audio_comm_name": 0,
        "audio_comm_location": 0,
        "stadium_id": 1,
        "home_stadium_id": 1,
        "home_uniform_id": 1,
        "away_uniform_id": 1,
        "home_uniform_team_id": 1,
        "away_uniform_team_id": 1,
        "primary_hue": 210,
        "primary_saturation": 80,
        "primary_brightness": 65,
        "secondary_hue": 0,
        "secondary_saturation": 0,
        "secondary_brightness": 95,
        "tertiary_hue": 35,
        "tertiary_saturation": 90,
        "tertiary_brightness": 85,
        "logo_id": 0,
        "logo_version": 1,
        "created": False,
        "uniform": {},
    }


def _now_iso():
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _new_profile_data(online_id="PS3Player", stubs=DEFAULT_STUBS, tickets=DEFAULT_TICKETS):
    cards = starter_cards()
    inventory = {str(c["id"]): c for c in cards}
    squad = {
        "lineup": [1001, 1002, 1003, 1004, 1005, 1006, 1007, 1008, 1009],
        "bench": [1010, 1011, 1012, 1013, 1014],
        "starters": [2001, 2002, 2003, 2004, 2005],
        "relief": [2006, 2007, 2008, 2009, 2010, 2011, 2012],
    }
    return {
        "schema": 1,
        "player_id": TEAM_ID,
        "username": online_id,
        "favorite_team_id": 1,
        "policy_accepted": True,
        "wallet": {"stubs": stubs, "tickets": tickets},
        "rating": 1500,
        "wins": 0,
        "losses": 0,
        "team": default_team(),
        "inventory": inventory,
        "next_item_id": 5000,
        "packs": [
            {"id": 9001, "name": "Standard Pack", "type": 1, "quantity": 5, "price": 1000}
        ],
        "squad": squad,
        "stadiums": [1, 2, 3],
        "logos": {},
        "games": [],
        "cloud_saves": [],
        "last_login": _now_iso(),
    }


class LocalProfile:
    """Atomic JSON-backed local profile for MLB 15 online & Diamond Dynasty."""

    def __init__(self, path, *, online_id="PS3Player", stubs=DEFAULT_STUBS, tickets=DEFAULT_TICKETS):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if self.path.exists():
            self.data = json.loads(self.path.read_text(encoding="utf-8"))
            if online_id and not self.data.get("username"):
                self.data["username"] = online_id
        else:
            self.data = _new_profile_data(online_id=online_id, stubs=stubs, tickets=tickets)
            self.save()

    @classmethod
    def from_name(cls, profile_dir, name, *, online_id="PS3Player", stubs=DEFAULT_STUBS, tickets=DEFAULT_TICKETS):
        if not PROFILE_NAME_RE.match(name):
            raise ValueError(f"Invalid profile name: {name!r}")
        return cls(Path(profile_dir) / f"{name}.json", online_id=online_id, stubs=stubs, tickets=tickets)

    def save(self):
        tmp = self.path.with_suffix(self.path.suffix + ".tmp")
        tmp.write_text(json.dumps(self.data, indent=2, sort_keys=True), encoding="utf-8")
        os.replace(tmp, self.path)

    @property
    def player_id(self):
        return int(self.data.get("player_id", TEAM_ID))

    @property
    def username(self):
        return str(self.data.get("username", "PS3Player"))

    @property
    def stubs(self):
        return int(self.data.get("wallet", {}).get("stubs", DEFAULT_STUBS))

    @property
    def tickets(self):
        return int(self.data.get("wallet", {}).get("tickets", DEFAULT_TICKETS))

    def has_team(self):
        return bool(self.data.get("team", {}).get("created", False))

    def touch_login(self, username=None):
        if username:
            self.data["username"] = xml_text(username, 32)
        self.data["last_login"] = _now_iso()
        self.save()

    def update_team(self, params, files=None, mark_created=False):
        team = self.data.setdefault("team", default_team())
        text_fields = ("name", "location", "abbreviation")
        int_fields = (
            "audio_comm_name", "audio_comm_location", "stadium_id", "home_stadium_id",
            "home_uniform_id", "away_uniform_id", "home_uniform_team_id", "away_uniform_team_id",
            "primary_hue", "primary_saturation", "primary_brightness",
            "secondary_hue", "secondary_saturation", "secondary_brightness",
            "tertiary_hue", "tertiary_saturation", "tertiary_brightness",
            "logo_id",
        )
        for k in text_fields:
            if k in params and params[k] != "":
                team[k] = xml_text(params[k], 64)
        for k in int_fields:
            if k in params and params[k] != "":
                team[k] = bounded_int(params[k], team.get(k, 0))
        for k, v in params.items():
            if k.startswith("uniform_"):
                team.setdefault("uniform", {})[k] = xml_text(v, 64)
        if files:
            for fname, info in files.items():
                data = info.get("data", b"")
                if data:
                    slot = str(bounded_int(params.get("logo_id", 1), 1))
                    team["logo_version"] = int(team.get("logo_version", 1)) + 1
                    self.data.setdefault("logos", {})[slot] = {
                        "version": team["logo_version"],
                        "b64": base64.b64encode(data).decode("ascii"),
                        "sha256": hashlib.sha256(data).hexdigest(),
                        "bytes": len(data),
                    }
        if mark_created:
            team["created"] = True
        self.save()
        return team

    def open_pack(self, pack_id=None):
        packs = self.data.setdefault("packs", [])
        chosen = None
        for p in packs:
            if p.get("quantity", 0) > 0 and (pack_id is None or p.get("id") == pack_id):
                chosen = p
                break
        if chosen is None:
            return []
        chosen["quantity"] -= 1
        next_id = int(self.data.get("next_item_id", 5000))
        pulled = default_pack_pool(next_id)
        self.data["next_item_id"] = next_id + len(pulled)
        inv = self.data.setdefault("inventory", {})
        for card in pulled:
            inv[str(card["id"])] = card
        self.save()
        return pulled

    def assign_player(self, group, slot_idx, item_id):
        squad = self.data.setdefault("squad", {})
        if group not in GROUP_SIZES:
            return False
        slots = squad.setdefault(group, [])
        if str(item_id) not in self.data.get("inventory", {}):
            return False
        idx = max(0, min(GROUP_SIZES[group] - 1, slot_idx))
        while len(slots) <= idx:
            slots.append(item_id)
        slots[idx] = item_id
        self.save()
        return True

    def swap_players(self, group1, slot1, group2, slot2):
        squad = self.data.setdefault("squad", {})
        g1 = squad.get(group1)
        g2 = squad.get(group2)
        if not g1 or not g2:
            return False
        if not (0 <= slot1 < len(g1) and 0 <= slot2 < len(g2)):
            return False
        g1[slot1], g2[slot2] = g2[slot2], g1[slot1]
        self.save()
        return True

    def record_game(self, params, files=None):
        gid = f"game-{len(self.data.get('games', [])) + 1}"
        won = str(params.get("win", params.get("result", "1"))).lower() in ("1", "true", "win", "w")
        if won:
            self.data["wins"] = int(self.data.get("wins", 0)) + 1
            reward = 250
        else:
            self.data["losses"] = int(self.data.get("losses", 0)) + 1
            reward = 100
        self.data.setdefault("wallet", {"stubs": DEFAULT_STUBS, "tickets": DEFAULT_TICKETS})
        self.data["wallet"]["stubs"] = int(self.data["wallet"].get("stubs", 0)) + reward
        entry = {
            "id": gid,
            "timestamp": _now_iso(),
            "won": won,
            "reward_stubs": reward,
            "attachments": sorted(files.keys()) if files else [],
        }
        self.data.setdefault("games", []).append(entry)
        self.save()
        return entry


# ---------------------------------------------------------------------------
# XML serialization helpers
# ---------------------------------------------------------------------------

def team_xml(profile):
    team = profile.data.get("team", default_team())
    attrs = {
        "id": team.get("id", TEAM_ID),
        "name": team.get("name", "Local Legends"),
        "location": team.get("location", "Local"),
        "abbreviation": team.get("abbreviation", "LOC"),
        "audio_comm_name": team.get("audio_comm_name", 0),
        "audio_comm_location": team.get("audio_comm_location", 0),
        "stadium_id": team.get("stadium_id", 1),
        "home_stadium_id": team.get("home_stadium_id", 1),
        "home_uniform_id": team.get("home_uniform_id", 1),
        "away_uniform_id": team.get("away_uniform_id", 1),
        "home_uniform_team_id": team.get("home_uniform_team_id", 1),
        "away_uniform_team_id": team.get("away_uniform_team_id", 1),
        "primary_hue": team.get("primary_hue", 210),
        "primary_saturation": team.get("primary_saturation", 80),
        "primary_brightness": team.get("primary_brightness", 65),
        "secondary_hue": team.get("secondary_hue", 0),
        "secondary_saturation": team.get("secondary_saturation", 0),
        "secondary_brightness": team.get("secondary_brightness", 95),
        "tertiary_hue": team.get("tertiary_hue", 35),
        "tertiary_saturation": team.get("tertiary_saturation", 90),
        "tertiary_brightness": team.get("tertiary_brightness", 85),
        "logo_id": team.get("logo_id", 0),
        "logo_version": team.get("logo_version", 1),
        "has_team": 1 if team.get("created") else 0,
        "dh_enabled": 0,
        "stubs": profile.stubs,
        "tickets": profile.tickets,
        "rating": profile.data.get("rating", 1500),
        "wins": profile.data.get("wins", 0),
        "losses": profile.data.get("losses", 0),
    }
    for k, v in (team.get("uniform") or {}).items():
        attrs[k] = v
    return elem("arena_team", attrs)


def _player_xml(card, tag="arena_player", extra=None):
    attrs = copy.copy(card)
    if extra:
        attrs.update(extra)
    return elem(tag, attrs)


def squad_lineup_xml(profile):
    inv = profile.data.get("inventory", {})
    squad = profile.data.get("squad", {})
    group_chunks = []
    for group_name in ("lineup", "bench", "starters", "relief"):
        ids = squad.get(group_name, [])
        items_xml = []
        for idx, cid in enumerate(ids):
            card = inv.get(str(cid))
            if not card:
                continue
            items_xml.append(_player_xml(card, "arena_player", {"slot": idx, "is_active": 1, "roster_id": cid}))
        group_chunks.append(elem(group_name, {"count": len(items_xml)}, "".join(items_xml)))
    return elem("arena_lineups", {"id": profile.player_id, "name": "Squad 1"}, "".join(group_chunks))


def roster_xml(profile):
    inv = profile.data.get("inventory", {})
    squad_ids = set()
    for ids in profile.data.get("squad", {}).values():
        squad_ids.update(int(x) for x in ids)
    rows = []
    for cid in sorted(inv.keys(), key=lambda x: int(x)):
        card = inv[cid]
        rows.append(_player_xml(card, "arena_player", {"is_active": 1 if int(cid) in squad_ids else 0}))
    return elem("arena_players", {"count": len(rows)}, "".join(rows))


def inventory_xml(profile):
    inv = profile.data.get("inventory", {})
    rows = [_player_xml(inv[cid], "item") for cid in sorted(inv.keys(), key=lambda x: int(x))]
    return elem("items", {"count": len(rows), "total_pages": 1, "page": 1}, "".join(rows))


def packs_xml(profile):
    rows = []
    for p in profile.data.get("packs", []):
        if p.get("quantity", 0) > 0:
            rows.append(elem("pack", p))
    return elem("packs", {"count": len(rows)}, "".join(rows))


def handle_dd_route(route, profile, params, files):
    """Handle Diamond Dynasty / inventory / marketplace / game_player routes."""
    if route == "arena_team.create":
        profile.update_team(params, files, mark_created=True)
        return team_xml(profile)

    if route in ("arena_team.edit_team", "arena_team.update_uniform", "arena_team.upload_creation"):
        profile.update_team(params, files, mark_created=profile.has_team())
        return team_xml(profile)

    if route == "arena_team.clear":
        profile.data["team"] = default_team()
        profile.save()
        return team_xml(profile)

    if route in ("arena_team.view", "arena_team.view_by_team", "arena_team.view_uniform",
                 "arena_team.validate_first_page", "arena_team.find_xi_teams", "arena_team.entitlement"):
        return team_xml(profile)

    if route == "arena_team.view_budget":
        return elem("budget", {"stubs": profile.stubs, "tickets": profile.tickets, "total": profile.stubs})

    if route == "arena_team.view_player":
        pid = str(params.get("id", params.get("player_id", "")))
        card = profile.data.get("inventory", {}).get(pid)
        return _player_xml(card, "arena_player") if card else elem("arena_player")

    if route == "arena_team_stats.view":
        return elem("arena_team_stats", {
            "wins": profile.data.get("wins", 0),
            "losses": profile.data.get("losses", 0),
            "rating": profile.data.get("rating", 1500),
            "runs": 0, "hits": 0, "home_runs": 0,
        })

    if route == "arena_home.panels":
        return (
            team_xml(profile)
            + elem("roster", {"count": len(profile.data.get("inventory", {}))})
            + elem("panels", {"count": 0, "has_team": 1 if profile.has_team() else 0})
        )

    if route in ("arena_squad.view_lineup", "arena_lineup.view", "arena_pitching_rotation.view"):
        return squad_lineup_xml(profile)

    if route == "arena_squad.view_inventory":
        return inventory_xml(profile)

    if route == "arena_squad.generate_lineup":
        return squad_lineup_xml(profile)

    if route in ("arena_squad.assign_player", "arena_lineup.assign_player", "arena_pitching_rotation.assign_player"):
        group = params.get("type", params.get("group", "lineup" if route != "arena_pitching_rotation.assign_player" else "starters"))
        slot = bounded_int(params.get("slot", params.get("slot_to", 0)), 0)
        item_id = bounded_int(params.get("player_id", params.get("arena_player_id", params.get("item_id", 0))), 0)
        if item_id:
            profile.assign_player(group, slot, item_id)
        return squad_lineup_xml(profile)

    if route in ("arena_squad.swap_player", "arena_squad.swap_position",
                 "arena_lineup.swap_defensive_position"):
        g1 = params.get("type1", params.get("group", "lineup"))
        g2 = params.get("type2", g1)
        s1 = bounded_int(params.get("slot_from", params.get("slot1", 0)), 0)
        s2 = bounded_int(params.get("slot_to", params.get("slot2", 0)), 0)
        profile.swap_players(g1, s1, g2, s2)
        return squad_lineup_xml(profile)

    if route in ("arena_player.view_roster", "arena_player.view_items"):
        return roster_xml(profile)

    if route in ("arena_player.view_card", "arena_player.view_card_hof"):
        pid = str(params.get("id", params.get("player_id", "")))
        card = profile.data.get("inventory", {}).get(pid)
        return _player_xml(card, "arena_player") if card else elem("arena_player")

    if route.startswith("arena_player."):
        return roster_xml(profile)

    if route.startswith("arena_player_training."):
        return elem("training", {"count": 0})

    if route == "arena_buy_stadiums.unlocked_stadiums":
        s_ids = profile.data.get("stadiums", [1, 2, 3])
        inner = "".join(elem("stadium", {"id": sid, "unlocked": 1}) for sid in s_ids)
        return elem("stadiums", {"count": len(s_ids)}, inner)

    if route == "arena_buy_stadiums.view_stadiums":
        s_ids = profile.data.get("stadiums", [1, 2, 3])
        inner = "".join(elem("stadium", {"id": sid, "price": 0, "unlocked": 1}) for sid in s_ids)
        return elem("stadiums", {"count": len(s_ids)}, inner)

    if route == "arena_buy_stadiums.buy_stadium":
        sid = bounded_int(params.get("stadium_id", params.get("id", 0)), 0)
        if sid and sid not in profile.data.setdefault("stadiums", []):
            profile.data["stadiums"].append(sid)
            profile.save()
        return elem("stadium", {"id": sid, "unlocked": 1, "stubs": profile.stubs})

    if route == "arena_achievements.view_patches":
        return elem("patches", {"count": 0})

    if route == "arena_achievements.view":
        return elem("achievements", {"count": 0})

    if route == "arena_audio.view":
        return elem("audio", {"comm_name": profile.data.get("team", {}).get("audio_comm_name", 0),
                              "comm_location": profile.data.get("team", {}).get("audio_comm_location", 0)})

    if route.startswith("arena_collection."):
        return elem("collections", {"count": 0, "reward": 0})

    if route in ("inventory.view", "inventory.view2"):
        return inventory_xml(profile)

    if route == "inventory.view_packs":
        return packs_xml(profile)

    if route == "inventory.open_pack":
        pid = bounded_int(params.get("pack_id", params.get("id", 0)), 0) or None
        pulled = profile.open_pack(pid)
        cards_xml = "".join(_player_xml(c, "item") for c in pulled)
        return elem("items", {"count": len(pulled)}, cards_xml)

    if route == "inventory.check_for_rewards":
        return elem("rewards", {"count": 0})

    if route == "items.total_pages":
        return elem("items", {"total_pages": 1, "count": len(profile.data.get("inventory", {}))})

    if route == "marketplace.sales_tax":
        return elem("marketplace", {"sales_tax": 0.10, "tax_rate": 10})

    if route.startswith("marketplace."):
        return elem("orders", {"count": 0, "total_pages": 0, "stubs": profile.stubs})

    if route == "orders.total_pages":
        return elem("orders", {"total_pages": 0, "count": 0})

    if route.startswith("dlc_item."):
        return elem("dlc_items", {"count": 0, "stubs": profile.stubs, "tickets": profile.tickets})

    if route in ("game_player.create_game_and_join_server", "game_player.create_game_and_join_server_cpu"):
        game_id = f"cpu-{uuid.uuid4().hex[:12]}"
        return elem("game", {
            "id": game_id,
            "game_id": game_id,
            "session_id": game_id,
            "status": "started",
            "server_address": "127.0.0.1",
            "server_port": 0,
        })

    if route in ("game_player.finish", "game_player.post_stats"):
        entry = profile.record_game(params, files)
        return elem("game", {
            "id": entry["id"],
            "reward_stubs": entry["reward_stubs"],
            "stubs": profile.stubs,
            "wins": profile.data.get("wins", 0),
            "losses": profile.data.get("losses", 0),
        })

    if route.startswith("game_player.") or route.startswith("arena_game."):
        return elem("game", {"status": "ok", "count": 0})

    if route == "game_archive.history":
        games = profile.data.get("games", [])
        rows = "".join(elem("game", g) for g in games[-20:])
        return elem("games", {"count": len(games)}, rows)

    if route in ("game_log.create", "game_log.view", "game_status.create"):
        return elem("game_log", {"status": "ok"})

    if route == "game.vcount":
        return elem("game", {"vcount": len(profile.data.get("games", []))})

    if route in ("team.vcount", "location.vcount"):
        return elem(route.split(".")[0], {"vcount": 1})

    if route.startswith("pitcher_rotation_energy."):
        return elem("energy", {"count": 0})

    return None
