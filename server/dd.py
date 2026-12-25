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
import xml.etree.ElementTree as ET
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

POSITION_CODE = {
    "P": 0, "SP": 0, "RP": 0, "CP": 0,
    "C": 1, "1B": 2, "2B": 3, "3B": 4, "SS": 5, "LF": 6, "CF": 7, "RF": 8,
    "DH": 2, "IF": 3, "OF": 7,
}

SQUAD_POS_FILTERS = ("SP", "RP", "CP", "C", "1B", "2B", "3B", "SS", "LF", "CF", "RF")
SQUAD_POS_FILTER_INDEX = {name: idx for idx, name in enumerate(SQUAD_POS_FILTERS)}
_RP_ROLES = frozenset({"RP", "LRP", "MRP", "SU", "MR", "LR"})

HAND_CODE = {"R": 0, "L": 1, "S": 2, "0": 0, "1": 1, "2": 2}

_RELIEF_SLOT_MAP = (
    (5, 0),  # idx 0 -> LRP
    (4, 0),  # idx 1 -> MRP
    (4, 1),  # idx 2 -> MRP
    (4, 2),  # idx 3 -> MRP
    (3, 0),  # idx 4 -> SU
    (3, 1),  # idx 5 -> SU
    (2, 0),  # idx 6 -> CP
)

_RELIEF_DISPLAY_ORDERS = ("LRP", "MRP", "MRP", "MRP", "SU", "SU", "CP")

AUDIO_TEAM_NAMES = (
    "Legends", "Aces", "Blaze", "Comets", "Dragons",
    "Eagles", "Falcons", "Giants", "Hawks", "Knights",
    "Lions", "Meteors", "Ninjas", "Outlaws", "Panthers",
    "Raptors", "Sharks", "Titans", "Vipers", "Wolves",
)

AUDIO_LOCATIONS = (
    "Atlanta", "Boston", "Chicago", "Dallas", "Denver",
    "Detroit", "Houston", "Miami", "New York", "Orlando",
    "Phoenix", "Portland", "San Diego", "Seattle", "Tampa",
    "Toronto", "Austin", "Charlotte", "Nashville", "St. Louis",
)

# Official pack catalog IDs from BCUS00236 item_data.xml (type_id=4).
SHOP_PACKS = (
    {
        "id": 10081,
        "item_id": 10081,
        "type_id": 4,
        "name": "Standard Pack",
        "cost": 1000,
        "display_cost": "1,000",
        "display_value": "1 Pack",
        "sku": "PACK_STD",
        "texture_name": "15_Standardpack",
        "description": "Standard Pack: Contains 6 Player Cards and 2 Items that could be Equipment or Sponsorships.",
    },
    {
        "id": 10142,
        "item_id": 10142,
        "type_id": 4,
        "name": "Position Players Pack",
        "cost": 1500,
        "display_cost": "1,500",
        "display_value": "1 Pack",
        "sku": "PACK_POS",
        "texture_name": "15_Positionpack",
        "description": "Position Players Pack: Contains 6 Position Player Cards and 2 Items that could be Equipment or Sponsorships.",
    },
    {
        "id": 10143,
        "item_id": 10143,
        "type_id": 4,
        "name": "Pitchers Pack",
        "cost": 1500,
        "display_cost": "1,500",
        "display_value": "1 Pack",
        "sku": "PACK_PIT",
        "texture_name": "15_Pitcherspack",
        "description": "Pitchers Pack: Contains 6 Pitcher Cards and 2 Items that could be Equipment or Sponsorships.",
    },
)

SHOP_PACK_BY_ID = {p["id"]: p for p in SHOP_PACKS}
SHOP_PACK_BY_SKU = {p["sku"].upper(): p for p in SHOP_PACKS}

_CATALOG_CACHE = {}


def load_catalog_items(content_dir=None):
    """Optionally load non-player items (type_id 1/2/3) from local item_data.xml."""
    if not content_dir:
        return []
    xml_path = Path(content_dir) / "item_data.xml"
    key = str(xml_path.resolve())
    if key in _CATALOG_CACHE:
        return _CATALOG_CACHE[key]
    if not xml_path.is_file():
        return []
    try:
        root = ET.fromstring(xml_path.read_text(encoding="utf-8", errors="ignore"))
    except ET.ParseError:
        return []
    items = []
    for node in root.findall("./items/item"):
        tid = node.attrib.get("type_id", "")
        if tid not in ("1", "2", "3"):
            continue
        try:
            item_id = int(node.attrib["id"])
        except (KeyError, ValueError):
            continue
        items.append({
            "id": item_id,
            "item_id": item_id,
            "type_id": int(tid),
            "name": node.attrib.get("name", f"Item {item_id}"),
            "description": node.attrib.get("description", ""),
            "texture_name": node.attrib.get("texture_name", "UnknownItem"),
            "rarity_id": int(node.attrib.get("rarity_id", "1") or 1),
            "quantity": 1,
        })
    _CATALOG_CACHE[key] = items
    return items


# Minimal, copyright-clean synthetic starter cards (fictional names) so a fresh
# profile immediately has a valid 25+ player Diamond Dynasty roster.
def _make_card(card_id, first, last, pos, ovr, rarity=2, team_id=1, is_pitcher=False, role="SP"):
    base_hit = max(45, min(92, ovr - 5))
    base_pit = max(45, min(94, ovr - 2)) if is_pitcher else 25
    return {
        "id": card_id,
        "item_id": card_id,
        "type_id": 0,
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


def _roll_ovr_and_rarity(rng):
    roll = rng.random()
    if roll < 0.06:
        ovr = rng.randint(88, 95)
        return ovr, 4  # Diamond
    if roll < 0.22:
        ovr = rng.randint(82, 87)
        return ovr, 3  # Gold
    if roll < 0.55:
        ovr = rng.randint(75, 81)
        return ovr, 2  # Silver
    ovr = rng.randint(68, 74)
    return ovr, 1  # Bronze / Common


SYNTHETIC_STARTER_IDS = frozenset(list(range(1001, 1015)) + list(range(2001, 2013)))


def _card_from_roster_player(src):
    card = _make_card(
        src["id"],
        src["first_name"],
        src["last_name"],
        src["position"],
        src["ovr"],
        rarity=src["rarity_id"],
        team_id=src.get("team_id", 1),
        is_pitcher=bool(src.get("is_pitcher")),
        role=src.get("role") or "SP",
    )
    card["roster_player_id"] = src["roster_player_id"]
    if src.get("online_id"):
        card["online_id"] = int(src["online_id"])
    card["team_id"] = int(src.get("team_id", 0))
    card["mlb_team_id"] = int(src.get("mlb_team_id", card["team_id"]))
    card["original_team_id"] = int(src.get("original_team_id", card["team_id"]))
    card["actionshot_handle"] = str(src.get("actionshot_handle", ""))
    card["has_actionshot"] = bool(src.get("has_actionshot", False))
    card["i_am_legend"] = bool(src.get("i_am_legend", False))
    card["jersey_number"] = int(src.get("jersey_number", 1))
    card["bats"] = src.get("bats", "R")
    card["throws"] = src.get("throws", "R")
    if "contact_right" in src:
        card["contact_right"] = int(src["contact_right"])
        card["contact_left"] = int(src.get("contact_left", card["contact_left"]))
        card["power_right"] = int(src["power_right"])
        card["power_left"] = int(src.get("power_left", card["power_left"]))
    for field in ("speed", "fielding_ability", "arm_strength", "arm_accuracy", "reaction_time"):
        if field in src:
            card[field] = int(src[field])
    return card


def build_real_starter_squad(roster_players):
    """Build a balanced 26-man MLB 15 starter squad from local live_roster.zip players.

    Returns (cards_list, squad_dict) on success, or (None, None) if the pool is too small.
    """
    if not roster_players or len(roster_players) < 26:
        return None, None

    rng = random.SystemRandom()
    used_ids = set()

    def _pick_starter(pos_filter, role_filter, ovr_range):
        is_pit = (pos_filter == ("P",))
        lo, hi = ovr_range
        # 1. Exact position + role + OVR range
        cands = [
            p for p in roster_players
            if p["id"] not in used_ids
            and p["position"] in pos_filter
            and (role_filter is None or p.get("role") in role_filter)
            and lo <= p["ovr"] <= hi
        ]
        # 2. Relax OVR range
        if not cands:
            cands = [
                p for p in roster_players
                if p["id"] not in used_ids
                and p["position"] in pos_filter
                and (role_filter is None or p.get("role") in role_filter)
            ]
        # 3. Relax role filter
        if not cands:
            cands = [
                p for p in roster_players
                if p["id"] not in used_ids and p["position"] in pos_filter
            ]
        # 4. Any unused hitter or pitcher
        if not cands:
            cands = [
                p for p in roster_players
                if p["id"] not in used_ids and bool(p.get("is_pitcher")) == is_pit
            ]
        if not cands:
            return None
        chosen = rng.choice(cands)
        used_ids.add(chosen["id"])
        return _card_from_roster_player(chosen)

    lineup_slots = [
        (("C",), None),
        (("1B",), None),
        (("2B",), None),
        (("3B",), None),
        (("SS",), None),
        (("LF",), None),
        (("CF",), None),
        (("RF",), None),
        (("1B", "LF", "RF", "3B"), None),
    ]
    silver_idxs = set(rng.sample(range(9), 2))
    lineup_cards = []
    for idx, (pfilt, rfilt) in enumerate(lineup_slots):
        ovr_rng = (78, 82) if idx in silver_idxs else (64, 76)
        card = _pick_starter(pfilt, rfilt, ovr_rng)
        if card is None:
            return None, None
        lineup_cards.append(card)

    bench_slots = [
        (("C",), None, (62, 74)),
        (("1B", "2B", "3B", "SS"), None, (62, 74)),
        (("1B", "2B", "3B", "SS"), None, (62, 74)),
        (("LF", "CF", "RF"), None, (62, 74)),
        (("LF", "CF", "RF"), None, (62, 74)),
    ]
    bench_cards = []
    for pfilt, rfilt, ovr_rng in bench_slots:
        card = _pick_starter(pfilt, rfilt, ovr_rng)
        if card is None:
            return None, None
        bench_cards.append(card)

    sp_cards = []
    for idx in range(5):
        ovr_rng = (78, 82) if idx == 0 else (64, 76)
        card = _pick_starter(("P",), ("SP",), ovr_rng)
        if card is None:
            return None, None
        sp_cards.append(card)

    rp_cards = []
    for idx in range(7):
        if idx == 6:
            card = _pick_starter(("P",), ("CP",), (74, 81))
        else:
            card = _pick_starter(("P",), ("RP",), (62, 75))
        if card is None:
            return None, None
        rp_cards.append(card)

    cards = lineup_cards + bench_cards + sp_cards + rp_cards
    squad = {
        "lineup": [c["id"] for c in lineup_cards],
        "bench": [c["id"] for c in bench_cards],
        "starters": [c["id"] for c in sp_cards],
        "relief": [c["id"] for c in rp_cards],
    }
    if (
        len(cards) != 26
        or len(squad["lineup"]) != 9
        or len(squad["bench"]) != 5
        or len(squad["starters"]) != 5
        or len(squad["relief"]) != 7
    ):
        return None, None
    return cards, squad


def _roll_real_pack_cards(roster_players, mode="standard", count=6):
    """Roll real MLB 15 cards from roster_players with fun tiered odds."""
    rng = random.SystemRandom()
    hitters = [p for p in roster_players if not p.get("is_pitcher")]
    pitchers = [p for p in roster_players if p.get("is_pitcher")]

    if mode == "position":
        want_flags = [False] * count
    elif mode == "pitchers":
        want_flags = [True] * count
    elif count == 6:
        want_flags = [False, False, False, False, True, True]
    else:
        want_flags = [rng.random() < 0.35 for _ in range(count)]

    def _pick_from(pool, min_rarity=None, max_rarity=None, used=()):
        candidates = [
            p for p in pool
            if p["id"] not in used
            and (min_rarity is None or p["rarity_id"] >= min_rarity)
            and (max_rarity is None or p["rarity_id"] <= max_rarity)
        ]
        if not candidates:
            candidates = [p for p in pool if p["id"] not in used] or pool
        return rng.choice(candidates)

    out = []
    used_ids = set()
    for i, want_p in enumerate(want_flags):
        pool = pitchers if want_p else hitters
        if not pool:
            pool = roster_players
        # Slot 0 guarantees at least Silver+ (rarity >= 2); last slot rolls boosted odds
        if i == 0:
            r = rng.random()
            if r < 0.08:
                src = _pick_from(pool, min_rarity=4, used=used_ids)
            elif r < 0.35:
                src = _pick_from(pool, min_rarity=3, used=used_ids)
            else:
                src = _pick_from(pool, min_rarity=2, used=used_ids)
        else:
            r = rng.random()
            if r < 0.04:
                src = _pick_from(pool, min_rarity=4, used=used_ids)
            elif r < 0.16:
                src = _pick_from(pool, min_rarity=3, max_rarity=3, used=used_ids)
            elif r < 0.42:
                src = _pick_from(pool, min_rarity=2, max_rarity=2, used=used_ids)
            elif r < 0.78:
                src = _pick_from(pool, min_rarity=1, max_rarity=1, used=used_ids)
            else:
                src = _pick_from(pool, max_rarity=0, used=used_ids)

        used_ids.add(src["id"])
        out.append(_card_from_roster_player(src))
    return out


def default_pack_pool(next_id, mode="standard", count=6):
    """Generate fictional player cards for a local pack or reward pool."""
    firsts = ("Leo", "Max", "Nico", "Troy", "Zane", "Reid", "Eli", "Gabe", "Hector", "Rico")
    lasts = ("Vargas", "Harper", "Keller", "Silva", "Boyd", "Stone", "Kim", "Ross", "Flynn", "Diaz")
    rng = random.SystemRandom()
    out = []
    for i in range(count):
        if mode == "position":
            is_p = False
        elif mode == "pitchers":
            is_p = True
        else:
            is_p = (i >= max(1, count - 2)) if count == 6 else (rng.random() < 0.35)
        ovr, rarity = _roll_ovr_and_rarity(rng)
        pos = "P" if is_p else rng.choice(POSITIONS[1:9])
        role = rng.choice(("SP", "RP", "CP")) if is_p else ""
        out.append(_make_card(
            next_id + i, rng.choice(firsts), rng.choice(lasts),
            pos, ovr, rarity=rarity, team_id=rng.randint(1, 30), is_pitcher=is_p, role=role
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


def _new_profile_data(online_id="PS3Player", stubs=DEFAULT_STUBS, tickets=DEFAULT_TICKETS, roster_players=None):
    cards = None
    squad = None
    if roster_players:
        cards, squad = build_real_starter_squad(roster_players)
    if cards is None or squad is None:
        cards = starter_cards()
        squad = {
            "lineup": [1001, 1002, 1003, 1004, 1005, 1006, 1007, 1008, 1009],
            "bench": [1010, 1011, 1012, 1013, 1014],
            "starters": [2001, 2002, 2003, 2004, 2005],
            "relief": [2006, 2007, 2008, 2009, 2010, 2011, 2012],
        }
    inventory = {str(c["id"]): c for c in cards}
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
        "items": {},
        "next_item_id": 5000,
        "next_purchase_id": 1,
        "packs": [
            {
                "id": 10081,
                "item_id": 10081,
                "type_id": 4,
                "name": "Standard Pack",
                "type": 1,
                "quantity": 5,
                "cost": 1000,
                "price": 1000,
                "texture_name": "15_Standardpack",
                "description": SHOP_PACK_BY_ID[10081]["description"],
            }
        ],
        "squad": squad,
        "stadiums": [1, 2, 3],
        "logos": {},
        "games": [],
        "cloud_saves": [],
        "tutorial_screens": [],
        "last_login": _now_iso(),
    }


class LocalProfile:
    """Atomic JSON-backed local profile for MLB 15 online & Diamond Dynasty."""

    def __init__(self, path, *, online_id="PS3Player", stubs=DEFAULT_STUBS, tickets=DEFAULT_TICKETS, roster_players=None):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if self.path.exists():
            self.data = json.loads(self.path.read_text(encoding="utf-8"))
            if online_id and not self.data.get("username"):
                self.data["username"] = online_id
            changed = self._migrate_legacy_data()
            if roster_players and self.upgrade_synthetic_starters(roster_players):
                changed = False  # already saved
            if changed:
                self.save()
        else:
            self.data = _new_profile_data(
                online_id=online_id, stubs=stubs, tickets=tickets, roster_players=roster_players
            )
            self.save()

    def upgrade_synthetic_starters(self, roster_players):
        """Migrate 32-bit online_id cards to 16-bit PLAYER_ID and replace unmapped starters."""
        if not roster_players:
            return False
        by_rid = {int(p["roster_player_id"]): p for p in roster_players}
        by_oid = {
            int(p["online_id"]): p
            for p in roster_players
            if p.get("online_id") and int(p["online_id"]) != int(p["roster_player_id"])
        }
        inv = self.data.setdefault("inventory", {})
        squad = self.data.get("squad", {})
        changed = False

        # Step A: Migrate already-owned real MLBPA cards from 32-bit online_id -> 16-bit PLAYER_ID
        oid_remap = {}
        for old_key in list(inv.keys()):
            try:
                old_id = int(old_key)
            except ValueError:
                continue
            src = by_oid.get(old_id)
            if not src:
                continue
            new_id = int(src["roster_player_id"])
            new_key = str(new_id)
            card = inv.pop(old_key)
            oid_remap[old_id] = new_id
            card["id"] = new_id
            card["item_id"] = new_id
            card["roster_player_id"] = new_id
            card["online_id"] = old_id
            if new_key in inv:
                inv[new_key]["quantity"] = int(inv[new_key].get("quantity", 1)) + int(card.get("quantity", 1))
            else:
                inv[new_key] = card
            changed = True

        if oid_remap:
            for grp in ("lineup", "bench", "starters", "relief"):
                if grp in squad:
                    squad[grp] = [oid_remap.get(int(cid), int(cid)) for cid in squad[grp]]
            changed = True

        # Step B: Replace legacy synthetic / unmapped starter IDs (not in by_rid)
        current_ids = []
        for grp in ("lineup", "bench", "starters", "relief"):
            current_ids.extend(int(x) for x in squad.get(grp, []))

        needs_squad_upgrade = bool(current_ids) and any(cid not in by_rid for cid in current_ids)
        if needs_squad_upgrade:
            cards, new_squad = build_real_starter_squad(roster_players)
            if cards is not None and new_squad is not None:
                remove_ids = {cid for cid in current_ids if cid not in by_rid}
                remove_ids.update(sid for sid in SYNTHETIC_STARTER_IDS if sid not in by_rid)
                for rid_rm in remove_ids:
                    inv.pop(str(rid_rm), None)
                for card in cards:
                    self._add_card_to_inventory(card)
                self.data["squad"] = new_squad
                changed = True

        # Step C: Refresh team_id / actionshot / handedness / attribute metadata on all matching MLBPA cards
        for card in inv.values():
            rid = int(card.get("roster_player_id", card.get("id", 0)) or 0)
            src = by_rid.get(rid)
            if not src:
                continue
            updates = [
                ("team_id", int(src.get("team_id", 0))),
                ("mlb_team_id", int(src.get("mlb_team_id", src.get("team_id", 0)))),
                ("original_team_id", int(src.get("original_team_id", src.get("team_id", 0)))),
                ("actionshot_handle", str(src.get("actionshot_handle", ""))),
                ("has_actionshot", bool(src.get("has_actionshot", False))),
                ("i_am_legend", bool(src.get("i_am_legend", False))),
            ]
            for field in ("bats", "throws"):
                if field in src:
                    updates.append((field, str(src[field])))
            for field in (
                "contact_left", "contact_right", "power_left", "power_right",
                "speed", "fielding_ability", "arm_strength", "arm_accuracy", "reaction_time",
            ):
                if field in src:
                    updates.append((field, int(src[field])))
            for field, val in updates:
                if card.get(field) != val:
                    card[field] = val
                    changed = True

        if changed:
            self.save()
        return changed

    def _migrate_legacy_data(self):
        changed = False
        if "items" not in self.data:
            self.data["items"] = {}
            changed = True
        if "next_purchase_id" not in self.data:
            self.data["next_purchase_id"] = 1
            changed = True
        for p in self.data.get("packs", []):
            if p.get("id") == 9001:
                meta = SHOP_PACK_BY_ID[10081]
                p["id"] = 10081
                p["item_id"] = 10081
                p["type_id"] = 4
                p["name"] = meta["name"]
                p["cost"] = meta["cost"]
                p["price"] = meta["cost"]
                p["texture_name"] = meta["texture_name"]
                p["description"] = meta["description"]
                changed = True
            elif p.get("id") in SHOP_PACK_BY_ID:
                meta = SHOP_PACK_BY_ID[p["id"]]
                for k in ("item_id", "type_id", "texture_name", "description", "cost"):
                    if k not in p:
                        p[k] = meta[k]
                        changed = True
        for card in self.data.get("inventory", {}).values():
            if "type_id" not in card:
                card["type_id"] = 0
                changed = True
        if "tutorial_screens" not in self.data or not isinstance(self.data["tutorial_screens"], list):
            self.data["tutorial_screens"] = []
            changed = True
        return changed

    @classmethod
    def from_name(cls, profile_dir, name, *, online_id="PS3Player", stubs=DEFAULT_STUBS, tickets=DEFAULT_TICKETS, roster_players=None):
        if not PROFILE_NAME_RE.match(name):
            raise ValueError(f"Invalid profile name: {name!r}")
        return cls(
            Path(profile_dir) / f"{name}.json",
            online_id=online_id,
            stubs=stubs,
            tickets=tickets,
            roster_players=roster_players,
        )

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

    def get_tutorial_screens(self):
        raw = self.data.get("tutorial_screens", [])
        if not isinstance(raw, list):
            return []
        seen = set()
        out = []
        for entry in raw:
            name = xml_text(entry, 128).strip()
            if name and name not in seen:
                seen.add(name)
                out.append(name)
        return out

    def merge_tutorial_screens_from_xml(self, raw_data):
        if raw_data is None:
            return False
        if isinstance(raw_data, bytes):
            text = raw_data.decode("utf-8", errors="replace")
        else:
            text = str(raw_data)
        text = text.replace("\x00", "").strip()
        if not text:
            return False
        try:
            root = ET.fromstring(text)
        except ET.ParseError:
            try:
                root = ET.fromstring(f"<_wrap>{text}</_wrap>")
            except ET.ParseError:
                return False
        existing = self.data.setdefault("tutorial_screens", [])
        if not isinstance(existing, list):
            existing = []
            self.data["tutorial_screens"] = existing
        seen = {xml_text(s, 128).strip() for s in existing if str(s).strip()}
        added = False
        for node in root.findall(".//tutorial_screens/screen"):
            name = xml_text(node.attrib.get("name", ""), 128).strip()
            if name and name not in seen:
                seen.add(name)
                existing.append(name)
                added = True
        if added:
            self.save()
        return added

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
                    m = re.search(r"(\d+)", str(fname))
                    if m:
                        slot = m.group(1)
                    else:
                        slot = str(bounded_int(params.get("logo_id", params.get("slot", 1)), 1))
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

    def get_logo_bytes(self, slot):
        entry = self.data.get("logos", {}).get(str(slot))
        if not entry:
            return None
        b64 = entry.get("b64")
        if not b64:
            return None
        try:
            return base64.b64decode(b64)
        except Exception:
            return None

    def buy_dlc_item(self, item_ref):
        """Buy a pack from SHOP_PACKS using Stubs; return (purchase_id, error)."""
        meta = None
        if isinstance(item_ref, int) or str(item_ref).isdigit():
            meta = SHOP_PACK_BY_ID.get(int(item_ref))
        if meta is None:
            meta = SHOP_PACK_BY_SKU.get(str(item_ref).strip().upper())
        if meta is None:
            return None, "Item not found."
        cost = int(meta["cost"])
        if self.stubs < cost:
            return None, "Insufficient Stubs."

        self.data.setdefault("wallet", {"stubs": DEFAULT_STUBS, "tickets": DEFAULT_TICKETS})
        self.data["wallet"]["stubs"] = self.stubs - cost

        packs = self.data.setdefault("packs", [])
        existing = next((p for p in packs if int(p.get("id", 0)) == meta["id"]), None)
        if existing is not None:
            existing["quantity"] = int(existing.get("quantity", 0)) + 1
        else:
            packs.append({
                "id": meta["id"],
                "item_id": meta["id"],
                "type_id": 4,
                "name": meta["name"],
                "type": 1,
                "quantity": 1,
                "cost": cost,
                "price": cost,
                "texture_name": meta["texture_name"],
                "description": meta["description"],
            })

        purchase_id = int(self.data.get("next_purchase_id", 1))
        self.data["next_purchase_id"] = purchase_id + 1
        self.save()
        return purchase_id, None

    def _add_card_to_inventory(self, card):
        inv = self.data.setdefault("inventory", {})
        key = str(card["id"])
        if key in inv:
            inv[key]["quantity"] = int(inv[key].get("quantity", 1)) + 1
        else:
            stored = copy.copy(card)
            stored["quantity"] = 1
            inv[key] = stored

    def open_pack(self, pack_id=None, catalog_items=None, roster_players=None):
        packs = self.data.setdefault("packs", [])
        chosen = None
        for p in packs:
            if p.get("quantity", 0) > 0 and (pack_id is None or int(p.get("id", 0)) == int(pack_id)):
                chosen = p
                break
        if chosen is None:
            return []
        chosen["quantity"] = int(chosen.get("quantity", 0)) - 1
        chosen_id = int(chosen.get("id", 10081))
        mode = "position" if chosen_id == 10142 else ("pitchers" if chosen_id == 10143 else "standard")
        if roster_players:
            pulled = _roll_real_pack_cards(roster_players, mode=mode, count=6)
        else:
            next_id = int(self.data.get("next_item_id", 5000))
            pulled = default_pack_pool(next_id, mode=mode, count=6)
            self.data["next_item_id"] = next_id + len(pulled)
        for card in pulled:
            self._add_card_to_inventory(card)

        if catalog_items:
            rng = random.SystemRandom()
            owned_items = self.data.setdefault("items", {})
            for _ in range(2):
                picked = copy.copy(rng.choice(catalog_items))
                ikey = str(picked["id"])
                if ikey in owned_items:
                    owned_items[ikey]["quantity"] = int(owned_items[ikey].get("quantity", 1)) + 1
                else:
                    owned_items[ikey] = copy.copy(picked)
                    owned_items[ikey]["quantity"] = 1
                picked["quantity"] = 1
                pulled.append(picked)

        self.save()
        return pulled

    def create_postgame_picks(self, roster_players=None):
        if roster_players:
            candidates = _roll_real_pack_cards(roster_players, mode="standard", count=10)
        else:
            next_id = int(self.data.get("next_item_id", 5000))
            candidates = default_pack_pool(next_id, mode="standard", count=10)
            self.data["next_item_id"] = next_id + len(candidates)
        winner = candidates[-1]
        self._add_card_to_inventory(winner)
        self.save()
        return candidates, len(candidates) - 1

    def assign_player(self, group, slot_idx, item_id):
        squad = self.data.setdefault("squad", {})
        if group not in GROUP_SIZES:
            return False
        inv = self.data.get("inventory", {})
        target_id = None
        if str(item_id) in inv:
            target_id = int(item_id)
        else:
            for k, card in inv.items():
                try:
                    rpid = int(card.get("roster_player_id", -1))
                except (TypeError, ValueError):
                    continue
                if rpid == int(item_id):
                    target_id = int(k)
                    break
        if target_id is None:
            return False
        slots = squad.setdefault(group, [])
        idx = max(0, min(GROUP_SIZES[group] - 1, slot_idx))
        while len(slots) <= idx:
            slots.append(target_id)
        old_id = int(slots[idx])
        if old_id == target_id:
            return True

        # If target_id already occupies another slot in the active squad, swap cleanly.
        for gname in ("lineup", "bench", "starters", "relief"):
            gslots = squad.get(gname, [])
            for j, existing in enumerate(gslots):
                if (gname != group or j != idx) and int(existing) == target_id:
                    gslots[j] = old_id
                    break

        slots[idx] = target_id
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

    def generate_best_lineup(self):
        inv = self.data.get("inventory", {})
        if len(inv) < 26:
            return False

        def _sort_key(item):
            cid_s, card = item
            return (
                -int(card.get("ovr", 0)),
                -int(card.get("rarity_id", 0)),
                str(card.get("last_name", "")),
                str(card.get("first_name", "")),
                int(cid_s),
            )

        ranked = sorted(inv.items(), key=_sort_key)
        used = set()

        def _pick(predicate):
            for cid_s, card in ranked:
                cid = int(cid_s)
                if cid in used:
                    continue
                if predicate(card):
                    used.add(cid)
                    return cid
            return None

        lineup = []
        for pos_name in ("C", "1B", "2B", "3B", "SS", "LF", "CF", "RF"):
            cid = _pick(lambda c, pn=pos_name: _card_matches_pos_filter(c, pn))
            if cid is None:
                cid = _pick(lambda c: not _is_pitcher_card(c))
            if cid is None:
                return False
            lineup.append(cid)

        dh_cid = _pick(lambda c: not _is_pitcher_card(c))
        if dh_cid is None:
            return False
        lineup.append(dh_cid)

        bench = []
        for _ in range(GROUP_SIZES["bench"]):
            cid = _pick(lambda c: not _is_pitcher_card(c))
            if cid is None:
                return False
            bench.append(cid)

        starters = []
        for _ in range(GROUP_SIZES["starters"]):
            cid = _pick(lambda c: _card_matches_pos_filter(c, "SP"))
            if cid is None:
                cid = _pick(lambda c: _is_pitcher_card(c))
            if cid is None:
                return False
            starters.append(cid)

        cp_cid = _pick(lambda c: _card_matches_pos_filter(c, "CP"))
        if cp_cid is None:
            cp_cid = _pick(lambda c: _card_matches_pos_filter(c, "RP"))
        if cp_cid is None:
            cp_cid = _pick(lambda c: _is_pitcher_card(c))
        if cp_cid is None:
            return False

        relievers = []
        for _ in range(GROUP_SIZES["relief"] - 1):
            cid = _pick(lambda c: _card_matches_pos_filter(c, "RP"))
            if cid is None:
                cid = _pick(lambda c: _is_pitcher_card(c))
            if cid is None:
                return False
            relievers.append(cid)
        relievers.append(cp_cid)

        self.data["squad"] = {
            "lineup": lineup,
            "bench": bench,
            "starters": starters,
            "relief": relievers,
        }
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
        "dh_enabled": "true" if team.get("dh_enabled") else "false",
        "budget": profile.stubs,
        "rating_escrow": 0,
        "uuid": str(uuid.uuid5(uuid.NAMESPACE_DNS, f"mlb15.team.{team.get('id', TEAM_ID)}")),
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
    for k, v in list(attrs.items()):
        if isinstance(v, bool):
            attrs[k] = "true" if v else "false"
    return elem(tag, attrs)


def _card_ui_attrs(card):
    team_id = int(card.get("mlb_team_id", card.get("team_id", 0)))
    return {
        "bat_hand": str(card.get("bats", "R") or "R").strip().upper()[:1] or "R",
        "throw_hand": str(card.get("throws", "R") or "R").strip().upper()[:1] or "R",
        "team": team_id,
        # Card template has 31-page widgets (indices 0..29 MLB teams, 30=Free Agent/neutral); -1 wraps to uint8 255.
        "mlb_team_color": team_id if 0 <= team_id < 30 else 30,
        # Card template has 6-page rarity widgets (indices 0..5).
        "rarity_id": max(0, min(5, int(card.get("rarity_id", 1)))),
    }


def _clamp_stat(val):
    return max(0, min(99, int(round(val))))


def compute_squad_stats(profile):
    """Compute squad attributes (con, pwr, spd, def, pit, ovr) from active squad cards."""
    inv = profile.data.get("inventory", {})
    squad = profile.data.get("squad", {})

    hitter_weighted = []
    for group_name, weight in (("lineup", 2), ("bench", 1)):
        for cid in squad.get(group_name, []):
            card = inv.get(str(cid))
            if card:
                hitter_weighted.append((card, weight))

    pitcher_cards = []
    for group_name in ("starters", "relief"):
        for cid in squad.get(group_name, []):
            card = inv.get(str(cid))
            if card:
                pitcher_cards.append(card)

    if hitter_weighted:
        total_w = sum(w for _, w in hitter_weighted)
        con = sum(((float(c.get("contact_left", 0)) + float(c.get("contact_right", 0))) / 2.0) * w for c, w in hitter_weighted) / total_w
        pwr = sum(((float(c.get("power_left", 0)) + float(c.get("power_right", 0))) / 2.0) * w for c, w in hitter_weighted) / total_w
        spd = sum(float(c.get("speed", 0)) * w for c, w in hitter_weighted) / total_w
        defn = sum(
            (
                (
                    float(c.get("fielding_ability", 0))
                    + float(c.get("arm_strength", 0))
                    + float(c.get("arm_accuracy", 0))
                    + float(c.get("reaction_time", 0))
                )
                / 4.0
            )
            * w
            for c, w in hitter_weighted
        ) / total_w
    else:
        con = pwr = spd = defn = 0.0

    pit = (sum(float(c.get("ovr", 0)) for c in pitcher_cards) / len(pitcher_cards)) if pitcher_cards else 0.0
    all_cards = [c for c, _ in hitter_weighted] + pitcher_cards
    ovr = (sum(float(c.get("ovr", 0)) for c in all_cards) / len(all_cards)) if all_cards else 0.0

    return {
        "con": _clamp_stat(con),
        "pwr": _clamp_stat(pwr),
        "spd": _clamp_stat(spd),
        "def": _clamp_stat(defn),
        "pit": _clamp_stat(pit),
        "ovr": _clamp_stat(ovr),
    }


def _is_pitcher_card(card):
    return bool(card.get("is_pitcher")) or str(card.get("position", "")).strip().upper() in ("P", "SP", "RP", "CP")


def _card_all_positions_codes(card):
    if _is_pitcher_card(card):
        return [0]
    raw_pos = str(card.get("position", "")).strip().upper()
    codes = []
    def _add(code):
        if 1 <= code <= 8 and code not in codes:
            codes.append(code)

    primary = _card_pos_code(card)
    if 1 <= primary <= 8:
        _add(primary)
    if raw_pos == "IF":
        for c in (2, 3, 4, 5):
            _add(c)
    elif raw_pos == "OF":
        for c in (6, 7, 8):
            _add(c)
    sec_map = (
        ("secondary_pos_c", 1),
        ("secondary_pos_1b", 2),
        ("secondary_pos_2b", 3),
        ("secondary_pos_3b", 4),
        ("secondary_pos_ss", 5),
        ("secondary_pos_lf", 6),
        ("secondary_pos_cf", 7),
        ("secondary_pos_rf", 8),
    )
    for key, code in sec_map:
        val = card.get(key)
        if val is True or str(val).strip().lower() in ("true", "1"):
            _add(code)
    if not codes:
        codes.append(2)
    return codes


def _card_all_positions_str(card):
    return ",".join(str(c) for c in _card_all_positions_codes(card))


def _card_matches_pos_filter(card, pos_filter):
    flt = str(pos_filter or "").strip().upper()
    if flt == "ALL":
        return True
    is_pit = _is_pitcher_card(card)
    if flt in ("SP", "RP", "CP"):
        if not is_pit:
            return False
        role = str(card.get("role") or card.get("display_position") or "").strip().upper()
        if flt == "SP":
            return role == "" or role == "SP"
        if flt == "RP":
            return role in _RP_ROLES
        return role == "CP"
    if flt in POSITION_CODE:
        if is_pit:
            return False
        target_code = POSITION_CODE[flt]
        raw_pos = str(card.get("position", "")).strip().upper()
        if raw_pos == flt:
            return True
        return target_code in _card_all_positions_codes(card)
    return False


def _lineup_slot_pos_value(group_name, card, used_lineup_pos):
    if group_name in ("starters", "relief"):
        return 0
    if group_name == "bench":
        code = _card_pos_code(card)
        return code if 1 <= code <= 8 else 2
    raw_pos = str(card.get("position", "")).strip().upper()
    if raw_pos == "DH" and 9 not in used_lineup_pos:
        lineup_pos = 9
    else:
        cand = _card_pos_code(card)
        if 1 <= cand <= 8 and cand not in used_lineup_pos:
            lineup_pos = cand
        else:
            lineup_pos = next((p for p in range(1, 10) if p not in used_lineup_pos), 9)
    used_lineup_pos.add(lineup_pos)
    return lineup_pos


def squad_lineup_xml(profile):
    inv = profile.data.get("inventory", {})
    squad = profile.data.get("squad", {})
    group_chunks = []
    used_lineup_pos = set()
    for group_name in ("lineup", "bench", "starters", "relief"):
        ids = squad.get(group_name, [])
        items_xml = []
        for idx, cid in enumerate(ids):
            card = inv.get(str(cid))
            if not card:
                continue
            pos_val = _lineup_slot_pos_value(group_name, card, used_lineup_pos)
            rpid = int(card.get("roster_player_id", cid))
            ui_attrs = _card_ui_attrs(card)
            display_order = (
                _RELIEF_DISPLAY_ORDERS[idx]
                if group_name == "relief" and idx < len(_RELIEF_DISPLAY_ORDERS)
                else str(idx + 1)
            )
            hand_col = ui_attrs["throw_hand"] if group_name in ("starters", "relief") else ui_attrs["bat_hand"]
            items_xml.append(_player_xml(card, "position", {
                "slot": idx,
                "is_active": 1,
                "roster_id": int(cid),
                "roster_player_id": rpid,
                "pos_value": pos_val,
                "in_squad": "true",
                "display_position": card.get("display_position", card.get("role") or card.get("position", "1B")),
                "display_order": display_order,
                "bat_hand": hand_col,
                "throw_hand": ui_attrs["throw_hand"],
                "team": ui_attrs["team"],
                "mlb_team_color": ui_attrs["mlb_team_color"],
                "rank": int(card.get("rank", card.get("ovr", 75))),
                "all_positions": _card_all_positions_str(card),
                "mlb_team_id": int(card.get("mlb_team_id", card.get("team_id", 0))),
                "original_team_id": int(card.get("original_team_id", card.get("team_id", 0))),
            }))
        group_chunks.append(elem(group_name, {"count": len(items_xml)}, "".join(items_xml)))
    group_chunks.append(elem("stats", compute_squad_stats(profile)))
    return elem("arena_lineups", {"id": profile.player_id, "name": "Squad 1"}, "".join(group_chunks))


def _bool_str(val):
    return "true" if val else "false"


def _card_pos_code(card):
    raw = card.get("position", 2)
    if isinstance(raw, int):
        return max(0, min(8, raw))
    key = str(raw).strip().upper()
    if key in POSITION_CODE:
        return POSITION_CODE[key]
    try:
        return max(0, min(8, int(key)))
    except ValueError:
        return 0 if card.get("is_pitcher") else 2


def _card_hand_code(val):
    key = str(val if val is not None else "R").strip().upper()
    return HAND_CODE.get(key, 0)


def _arena_player_attrs(card, *, is_active, rwodh_pos=-1, rwodh_ord=-1, role=0,
                        pitching_role=None, pitching_position=None, jersey_number=None):
    cid = int(card.get("id", 0))
    roster_pid = int(card.get("roster_player_id", cid))
    first_name = str(card.get("first_name", "") or "")
    last_name = str(card.get("last_name", "") or "")
    if not first_name and not last_name:
        parts = str(card.get("name", "Player One")).split(" ", 1)
        first_name = parts[0]
        last_name = parts[1] if len(parts) > 1 else ""

    is_pitcher = bool(card.get("is_pitcher")) or (pitching_role is not None)
    pos_code = 0 if is_pitcher else _card_pos_code(card)
    if pos_code == 0 and not is_pitcher:
        pos_code = 2

    raw_pos = str(card.get("position", "")).strip().upper()
    sec_pos = {
        "secondary_pos_c": "false",
        "secondary_pos_1b": "true" if raw_pos == "IF" else "false",
        "secondary_pos_2b": "false",
        "secondary_pos_3b": "true" if raw_pos == "IF" else "false",
        "secondary_pos_ss": "true" if raw_pos == "IF" else "false",
        "secondary_pos_lf": "true" if raw_pos == "OF" else "false",
        "secondary_pos_cf": "false",
        "secondary_pos_rf": "true" if raw_pos == "OF" else "false",
    }

    raw_jnum = card.get("jersey_number")
    try:
        card_jnum = int(raw_jnum) if raw_jnum is not None else 0
    except (TypeError, ValueError):
        card_jnum = 0
    if 1 <= card_jnum <= 99:
        jnum = card_jnum
    elif jersey_number is not None:
        jnum = jersey_number
    else:
        jnum = (abs(cid) % 99) + 1
    attrs = {
        "id": cid,
        "roster_player_id": roster_pid,
        "first_name": first_name,
        "last_name": last_name,
        "age": int(card.get("age", 25)),
        "weight": int(card.get("weight", 205)),
        "height": int(card.get("height", 73)),
        "skin_tone": int(card.get("skin_tone", 2)),
        "position": pos_code,
        "role": int(role),
        "service_years": int(card.get("service_years", 2)),
        "throw_hand": _card_hand_code(card.get("throws", card.get("throw_hand", "R"))),
        "bat_hand": _card_hand_code(card.get("bats", card.get("bat_hand", "R"))),
        **sec_pos,
        "has_actionshot": _bool_str(bool(card.get("has_actionshot", False))),
        "i_am_legend": _bool_str(bool(card.get("i_am_legend", False))),
        "team_id": int(card.get("team_id", 0)),
        "original_team_id": int(card.get("original_team_id", card.get("team_id", 0))),
        "jersey_number": int(jnum),
        "original_jersey_number": int(jnum),
        "first_name_id": int(card.get("first_name_id", 0)),
        "last_name_id": int(card.get("last_name_id", 0)),
        "anim_walkup": 0,
        "anim_take_pitch_strike": 0,
        "anim_practice_swing": 0,
        "anim_stride": 0,
        "anim_take_pitch": 0,
        "anim_miss": 0,
        "anim_homerun_left": 0,
        "anim_homerun_right": 0,
        "is_active": _bool_str(is_active),
        "rwodh_pos": int(rwodh_pos),
        "rwodh_ord": int(rwodh_ord),
        "ovr": int(card.get("ovr", 75)),
        "energy": int(card.get("energy", 100)),
    }
    if pitching_role is not None and pitching_position is not None:
        attrs["pitching_role"] = int(pitching_role)
        attrs["pitching_position"] = int(pitching_position)
    return attrs


def arena_players_xml(profile):
    """Serialize <arena_players total="N"> matching BCUS00236 parsers."""
    inv = profile.data.get("inventory", {})
    squad = profile.data.get("squad", {})
    seen = set()
    rows = []

    def _emit(cid, **kw):
        key = str(cid)
        card = inv.get(key)
        if not card or key in seen:
            return
        seen.add(key)
        jersey = ((len(rows) * 3 + 7) % 99) + 1
        rows.append(elem("arena_player", _arena_player_attrs(card, jersey_number=jersey, **kw)))

    # 1. Starting lineup (9 active hitters, unique rwodh_pos in 1..9 & rwodh_ord in 0..8)
    used_pos = set()
    for idx, cid in enumerate(squad.get("lineup", [])[:9]):
        card = inv.get(str(cid))
        if not card or str(cid) in seen:
            continue
        raw_pos = str(card.get("position", "")).strip().upper()
        if raw_pos == "DH" and 9 not in used_pos:
            lineup_pos = 9
        else:
            cand = _card_pos_code(card)
            if 1 <= cand <= 8 and cand not in used_pos:
                lineup_pos = cand
            else:
                lineup_pos = next((p for p in range(1, 10) if p not in used_pos), 9)
        used_pos.add(lineup_pos)
        _emit(cid, is_active=True, rwodh_pos=lineup_pos, rwodh_ord=idx, role=0)

    # 2. Bench hitters (first 4 active => 13 active hitters; rest inactive so active total = 25)
    for idx, cid in enumerate(squad.get("bench", [])):
        _emit(cid, is_active=(idx < 4), rwodh_pos=-1, rwodh_ord=-1, role=0)

    # 3. Starting rotation (5 active SP, pitching_role=1, pitching_position=0..4)
    for idx, cid in enumerate(squad.get("starters", [])[:5]):
        _emit(
            cid,
            is_active=True,
            rwodh_pos=-1,
            rwodh_ord=-1,
            role=1,
            pitching_role=1,
            pitching_position=idx,
        )

    # 4. Bullpen (7 active RP/CP mapped strictly inside func_00729708 bounds)
    for idx, cid in enumerate(squad.get("relief", [])[:7]):
        p_role, p_pos = _RELIEF_SLOT_MAP[idx]
        _emit(
            cid,
            is_active=True,
            rwodh_pos=-1,
            rwodh_ord=-1,
            role=p_role,
            pitching_role=p_role,
            pitching_position=p_pos,
        )

    # 5. Any remaining inventory cards (inactive, no pitching_role/pitching_position)
    for cid in sorted(inv.keys(), key=lambda x: int(x)):
        if cid in seen:
            continue
        card = inv[cid]
        role = 4 if card.get("is_pitcher") else 0
        _emit(cid, is_active=False, rwodh_pos=-1, rwodh_ord=-1, role=role)

    return elem("arena_players", {"total": len(rows)}, "".join(rows))


def roster_xml(profile):
    return arena_players_xml(profile)


def _pack_item_attrs(pack):
    pid = int(pack.get("id", 10081))
    meta = SHOP_PACK_BY_ID.get(pid, {})
    return {
        "id": pid,
        "item_id": pid,
        "type_id": 4,
        "name": pack.get("name", meta.get("name", "Standard Pack")),
        "description": pack.get("description", meta.get("description", "")),
        "texture_name": pack.get("texture_name", meta.get("texture_name", "15_Standardpack")),
        "quantity": int(pack.get("quantity", 0)),
        "can_sell": "true",
        "rarity_id": 1,
    }


def _in_squad_ids(profile):
    squad_ids = set()
    for ids in profile.data.get("squad", {}).values():
        squad_ids.update(int(x) for x in ids)
    return squad_ids


def inventory_xml(profile):
    inv = profile.data.get("inventory", {})
    rows = []
    for cid in sorted(inv.keys(), key=lambda x: int(x)):
        card = inv[cid]
        extra = {"type_id": 0, "quantity": int(card.get("quantity", 1))}
        extra.update(_card_ui_attrs(card))
        rows.append(_player_xml(card, "item", extra))
    owned_items = profile.data.get("items", {})
    for iid in sorted(owned_items.keys(), key=lambda x: int(x)):
        it = owned_items[iid]
        rows.append(elem("item", {
            "id": int(it.get("id", iid)),
            "item_id": int(it.get("item_id", iid)),
            "type_id": int(it.get("type_id", 2)),
            "name": it.get("name", f"Item {iid}"),
            "description": it.get("description", ""),
            "texture_name": it.get("texture_name", "UnknownItem"),
            "rarity_id": int(it.get("rarity_id", 1)),
            "quantity": int(it.get("quantity", 1)),
        }))
    for p in profile.data.get("packs", []):
        if int(p.get("quantity", 0)) > 0:
            rows.append(elem("item", _pack_item_attrs(p)))
    return elem("items", {"count": len(rows), "total_pages": 1, "page": 1}, "".join(rows))


def packs_xml(profile):
    """inventory.view_packs (func_001F8844) expects <items><item type_id="4" .../></items>."""
    rows = []
    for p in profile.data.get("packs", []):
        if int(p.get("quantity", 0)) > 0:
            rows.append(elem("item", _pack_item_attrs(p)))
    return elem("items", {"count": len(rows)}, "".join(rows))


def squad_inventory_xml(profile, params=None):
    """arena_squad.view_inventory (func_0024B844) expects arena_cards, current_tab, dynamic_filters."""
    params = params or {}
    raw_filter = (
        params.get("filter_pos_name")
        or params.get("position")
        or params.get("pos_filter")
        or ""
    )
    flt = str(raw_filter).strip().upper()
    if flt == "DD":
        tab_idx = 0
    else:
        if flt != "ALL" and flt not in SQUAD_POS_FILTER_INDEX:
            flt = SQUAD_POS_FILTERS[0]
        # dd_MySquad has 12 tabs: 0=star/DD, 1=SP .. 11=RF
        tab_idx = SQUAD_POS_FILTER_INDEX.get(flt, 0) + 1

    inv = profile.data.get("inventory", {})
    squad_ids = _in_squad_ids(profile)
    matched = [
        (cid, card)
        for cid, card in inv.items()
        if _card_matches_pos_filter(card, flt)
    ]
    matched.sort(key=lambda item: (
        -int(item[1].get("ovr", 0)),
        -int(item[1].get("rarity_id", 0)),
        str(item[1].get("last_name", "")),
        str(item[1].get("first_name", "")),
        int(item[0]),
    ))
    rows = []
    for cid, card in matched:
        rpid = int(card.get("roster_player_id", cid))
        extra = {
            "in_squad": _bool_str(int(cid) in squad_ids),
            "display_position": card.get("display_position", card.get("role") or card.get("position", "1B")),
            "rank": int(card.get("rank", card.get("ovr", 75))),
            "mlb_team_id": int(card.get("mlb_team_id", card.get("team_id", 0))),
            "original_team_id": int(card.get("original_team_id", card.get("team_id", 0))),
            "all_positions": _card_all_positions_str(card),
            "roster_id": int(cid),
            "roster_player_id": rpid,
        }
        extra.update(_card_ui_attrs(card))
        rows.append(_player_xml(card, "arena_card", extra))
    return (
        elem("arena_cards", {"count": len(rows)}, "".join(rows))
        + elem("current_tab", {"current_tab": tab_idx})
        + elem("dynamic_filters", {
            "dynamic_pos_filter": ",".join(SQUAD_POS_FILTERS),
            "dynamic_pos_filter_default": SQUAD_POS_FILTERS[0],
        })
    )


def shop_items_xml(filter_name=""):
    """dlc_item.view (func_00250810) expects <items><item .../></items> matching commerce_store_*.xml."""
    flt = str(filter_name or "").strip().upper()
    if flt in ("RTTS", "FRANCHISE"):
        return elem("items", {"count": 0})
    rows = []
    for p in SHOP_PACKS:
        rows.append(elem("item", {
            "id": p["id"],
            "name": p["name"],
            "cost": p["cost"],
            "display_cost": p["display_cost"],
            "display_value": p["display_value"],
            "sku": p["sku"],
            "texture_name": p["texture_name"],
            "description": p["description"],
        }))
    return elem("items", {"count": len(rows)}, "".join(rows))


def original_teams_xml(profile, roster_players=None):
    """mlb_players.original_teams (func_00241094) maps roster_player_id -> team_id + actionshot_handle."""
    rows = []
    if roster_players:
        for p in roster_players:
            handle = p.get("actionshot_handle", "")
            rows.append(elem("player", {
                "roster_player_id": int(p["roster_player_id"]),
                "team_id": int(p.get("original_team_id", p.get("team_id", 0))),
                "actionshot_handle": handle,
            }))
    else:
        for card in profile.data.get("inventory", {}).values():
            handle = card.get("actionshot_handle", "")
            if not handle:
                continue
            rows.append(elem("player", {
                "roster_player_id": int(card.get("roster_player_id", card.get("id", 0))),
                "team_id": int(card.get("original_team_id", card.get("team_id", 0))),
                "actionshot_handle": handle,
            }))
    return elem("original_teams", {"count": len(rows)}, "".join(rows))


def handle_dd_route(route, profile, params, files, catalog_items=None, roster_players=None):
    """Handle Diamond Dynasty / inventory / marketplace / game_player routes."""
    if route == "arena_team.create":
        profile.update_team(params, files, mark_created=True)
        return team_xml(profile) + arena_players_xml(profile)

    if route in ("arena_team.edit_team", "arena_team.update_uniform", "arena_team.upload_creation"):
        profile.update_team(params, files, mark_created=profile.has_team())
        return team_xml(profile) + (arena_players_xml(profile) if profile.has_team() else "")

    if route == "arena_team.clear":
        profile.data["team"] = default_team()
        profile.save()
        return team_xml(profile)

    if route == "arena_team.view":
        if not profile.has_team():
            return ""
        return team_xml(profile) + arena_players_xml(profile)

    if route == "arena_team.view_by_team":
        return team_xml(profile) + arena_players_xml(profile)

    if route in ("arena_team.view_uniform", "arena_team.validate_first_page",
                 "arena_team.find_xi_teams", "arena_team.entitlement"):
        return team_xml(profile)

    if route == "arena_team.view_budget":
        return team_xml(profile)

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
            + elem("squad_stats", compute_squad_stats(profile))
            + elem("roster", {"count": len(profile.data.get("inventory", {}))})
            + elem("panels", {"count": 0, "has_team": 1 if profile.has_team() else 0})
        )

    if route in ("arena_squad.view_lineup", "arena_lineup.view", "arena_pitching_rotation.view"):
        return squad_lineup_xml(profile)

    if route == "arena_squad.view_inventory":
        return squad_inventory_xml(profile, params)

    if route == "arena_squad.generate_lineup":
        profile.generate_best_lineup()
        return squad_lineup_xml(profile)

    if route in ("arena_squad.assign_player", "arena_lineup.assign_player", "arena_pitching_rotation.assign_player"):
        group = params.get("type", params.get("group", "lineup" if route != "arena_pitching_rotation.assign_player" else "starters"))
        slot = bounded_int(params.get("slot", params.get("slot_to", 0)), 0)
        item_id = bounded_int(
            params.get("roster_id", params.get("player_id", params.get("arena_player_id", params.get("item_id", 0)))),
            0,
        )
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

    if route == "arena_player.create_picks":
        candidates, winner_idx = profile.create_postgame_picks(roster_players=roster_players)
        cards_xml = "".join(
            _player_xml(c, "arena_card", {
                "in_squad": "false",
                "display_position": c.get("display_position", c.get("role") or c.get("position", "1B")),
                "rank": int(c.get("rank", c.get("ovr", 75))),
                **_card_ui_attrs(c),
            })
            for c in candidates
        )
        return (
            elem("arena_cards", {"count": len(candidates)}, cards_xml)
            + elem("final_result", {"result": winner_idx, "last": winner_idx})
        )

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
        teams_xml = "".join(elem("team", {"index": i, "name": n}) for i, n in enumerate(AUDIO_TEAM_NAMES))
        locs_xml = "".join(elem("location", {"index": i, "name": n}) for i, n in enumerate(AUDIO_LOCATIONS))
        return (
            elem("teams", {"total": len(AUDIO_TEAM_NAMES)}, teams_xml)
            + elem("locations", {"total": len(AUDIO_LOCATIONS)}, locs_xml)
        )

    if route == "mlb_players.original_teams":
        return original_teams_xml(profile, roster_players=roster_players)

    if route.startswith("arena_collection."):
        return elem("collections", {"count": 0, "reward": 0})

    if route in ("inventory.view", "inventory.view2"):
        return inventory_xml(profile)

    if route == "inventory.view_packs":
        return packs_xml(profile)

    if route == "inventory.open_pack":
        pid = bounded_int(params.get("item_id", params.get("pack_id", params.get("id", 0))), 0) or None
        pulled = profile.open_pack(pid, catalog_items=catalog_items, roster_players=roster_players)
        cards_xml = "".join(
            _player_xml(c, "item", _card_ui_attrs(c) if int(c.get("type_id", 0)) == 0 else None)
            for c in pulled
        )
        return elem("items", {"count": len(pulled)}, cards_xml)

    if route == "inventory.check_for_rewards":
        return elem("items", {"count": 0})

    if route == "items.total_pages":
        return elem("items", {"total_pages": 1, "count": len(profile.data.get("inventory", {}))})

    if route == "marketplace.sales_tax":
        return elem("marketplace", {"sales_tax": 0.10, "tax_rate": 10})

    if route.startswith("marketplace."):
        return elem("orders", {"count": 0, "total_pages": 0, "stubs": profile.stubs})

    if route == "orders.total_pages":
        return elem("orders", {"total_pages": 0, "count": 0})

    if route == "dlc_item.view":
        return shop_items_xml(params.get("filter", ""))

    if route == "dlc_item.buy":
        item_ref = params.get("item_id", params.get("id", params.get("sku", "")))
        purchase_id, err = profile.buy_dlc_item(item_ref)
        if err is not None:
            return elem("purchase_id", {"id": 0, "error": err})
        return elem("purchase_id", {"id": purchase_id})

    if route == "dlc_item.purchase_complete":
        pid = bounded_int(params.get("purchase_id", params.get("id", 0)), 0)
        return elem("purchase", {"id": pid, "status": "complete", "stubs": profile.stubs})

    if route.startswith("dlc_item."):
        return elem("items", {"count": 0, "stubs": profile.stubs, "tickets": profile.tickets})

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
