"""Local roster & content update manifest helper for MLB 15 (PS3).

When --roster-source <dir> is provided (or server/content/ exists), files inside
that directory are served at http://127.0.0.1:<port>/content/<name> with real
MD5 checksums.

content_update.latest matches the exact XML schema parsed by BCUS00236:
  - LIVE_ROSTERS (func_000B1E14):
      <content_update id="..." name="..." description="..." uuid="..."
                      created_at="..." data_md5="..." content_url="..."/>
  - PLAYER_RETIREMENTS (func_000B3960):
      <content_update uuid="..." content_url="..."/>
"""

import hashlib
import struct
import uuid
import zipfile
from pathlib import Path

from xml_proto import elem

_POS_NAMES = {
    0: "P", 1: "C", 2: "1B", 3: "2B", 4: "3B",
    5: "SS", 6: "LF", 7: "CF", 8: "RF",
}
_ROLE_NAMES = {0: "SP", 1: "RP", 2: "CP"}
_PLR_PROF_STRIDE = 0x8E
_PLR_ATT_STRIDE = 38
_ROSTER_HLPR_STRIDE = 0x1F7
_ACTIONSHOT_STRIP = str.maketrans("", "", " '.,`-")

# 2015 MiLB (D_TEAM_PROF indices 34..123) -> 0-based MLB parent team_id (0..29).
# Minor-league teams are grouped by MiLB league/division, NOT in MLB 0..29 order.
_MINOR_TO_MLB_TEAM = {
    # AAA (34..63)
    34: 4,   # Buffalo Bisons -> TOR
    35: 1,   # Pawtucket Red Sox -> BOS
    36: 9,   # Rochester Red Wings -> MIN
    37: 2,   # Scranton/WB RailRiders -> NYY
    38: 19,  # Lehigh Valley IronPigs -> PHI
    39: 17,  # Syracuse Chiefs -> WSH
    40: 15,  # Gwinnett Braves -> ATL
    41: 3,   # Durham Bulls -> TB
    42: 0,   # Norfolk Tides -> BAL
    43: 5,   # Charlotte Knights -> CWS
    44: 6,   # Columbus Clippers -> CLE
    45: 21,  # Louisville Bats -> CIN
    46: 23,  # Indianapolis Indians -> PIT
    47: 7,   # Toledo Mud Hens -> DET
    48: 22,  # Colorado Springs Sky Sox -> MIL
    49: 20,  # Iowa Cubs -> CHC
    50: 27,  # Oklahoma City Dodgers -> LAD
    51: 8,   # Omaha Storm Chasers -> KC
    52: 24,  # Memphis Redbirds -> STL
    53: 11,  # Nashville Sounds -> OAK
    54: 16,  # New Orleans Zephyrs -> MIA
    55: 13,  # Round Rock Express -> TEX
    56: 14,  # Fresno Grizzlies -> HOU
    57: 25,  # Reno Aces -> ARI
    58: 29,  # Sacramento River Cats -> SF
    59: 12,  # Tacoma Rainiers -> SEA
    60: 26,  # Albuquerque Isotopes -> COL
    61: 28,  # El Paso Chihuahuas -> SD
    62: 18,  # Las Vegas 51s -> NYM
    63: 10,  # Salt Lake Bees -> LAA
    # AA (64..93)
    64: 4,   # New Hampshire Fisher Cats -> TOR
    65: 18,  # Binghamton Mets -> NYM
    66: 26,  # New Britain Rock Cats -> COL
    67: 19,  # Reading Fightin Phils -> PHI
    68: 1,   # Portland Sea Dogs -> BOS
    69: 2,   # Trenton Thunder -> NYY
    70: 23,  # Altoona Curve -> PIT
    71: 7,   # Erie SeaWolves -> DET
    72: 0,   # Bowie Baysox -> BAL
    73: 29,  # Richmond Flying Squirrels -> SF
    74: 6,   # Akron RubberDucks -> CLE
    75: 17,  # Harrisburg Senators -> WSH
    76: 9,   # Chattanooga Lookouts -> MIN
    77: 5,   # Birmingham Barons -> CWS
    78: 3,   # Montgomery Biscuits -> TB
    79: 12,  # Jackson Generals -> SEA
    80: 20,  # Tennessee Smokies -> CHC
    81: 21,  # Pensacola Blue Wahoos -> CIN
    82: 15,  # Mississippi Braves -> ATL
    83: 16,  # Jacksonville Suns -> MIA
    84: 25,  # Mobile BayBears -> ARI
    85: 22,  # Biloxi Shuckers -> MIL
    86: 24,  # Springfield Cardinals -> STL
    87: 8,   # NW Arkansas Naturals -> KC
    88: 27,  # Tulsa Drillers -> LAD
    89: 10,  # Arkansas Travelers -> LAA
    90: 14,  # Corpus Christi Hooks -> HOU
    91: 13,  # Frisco RoughRiders -> TEX
    92: 28,  # San Antonio Missions -> SD
    93: 11,  # Midland RockHounds -> OAK
    # A (94..123)
    94: 12,  # Bakersfield Blaze -> SEA
    95: 26,  # Modesto Nuts -> COL
    96: 29,  # San Jose Giants -> SF
    97: 11,  # Stockton Ports -> OAK
    98: 25,  # Visalia Rawhide -> ARI
    99: 13,  # High Desert Mavericks -> TEX
    100: 10, # Inland Empire 66ers -> LAA
    101: 28, # Lake Elsinore Storm -> SD
    102: 14, # Lancaster JetHawks -> HOU
    103: 27, # Rancho Cucamonga Quakes -> LAD
    104: 0,  # Frederick Keys -> BAL
    105: 6,  # Lynchburg Hillcats -> CLE
    106: 17, # Potomac Nationals -> WSH
    107: 8,  # Wilmington Blue Rocks -> KC
    108: 15, # Carolina Mudcats -> ATL
    109: 20, # Myrtle Beach Pelicans -> CHC
    110: 1,  # Salem Red Sox -> BOS
    111: 5,  # Winston-Salem Dash -> CWS
    112: 22, # Brevard County Manatees -> MIL
    113: 19, # Clearwater Threshers -> PHI
    114: 21, # Daytona Cubs/Tortugas -> CIN
    115: 4,  # Dunedin Blue Jays -> TOR
    116: 7,  # Lakeland Flying Tigers -> DET
    117: 2,  # Tampa Yankees -> NYY
    118: 3,  # Charlotte Stone Crabs -> TB
    119: 9,  # Fort Myers Miracle -> MIN
    120: 16, # Jupiter Hammerheads -> MIA
    121: 24, # Palm Beach Cardinals -> STL
    122: 18, # St. Lucie Mets -> NYM
    123: 23, # Bradenton Marauders -> PIT
}


def _clean_actionshot_part(text):
    return str(text or "").translate(_ACTIONSHOT_STRIP)


def _parse_roster_team_map(rosters_bin):
    """Map 1-based player index -> 0-based MLB team_id from ROSTERS_PS3.BIN D_ROSTER_HLPR."""
    if not rosters_bin:
        return {}
    data_tag = rosters_bin.find(b"[DATA]D_TEAM_PROF\x00")
    if data_tag == -1:
        return {}
    hlpr_data = rosters_bin.find(b"D_ROSTER_HLPR\x00", data_tag)
    if hlpr_data == -1 or hlpr_data + 20 > len(rosters_bin):
        return {}
    hcnt = struct.unpack_from(">I", rosters_bin, hlpr_data + 16)[0]
    hstart = hlpr_data + 20

    direct = {}
    legends = {}
    minors = {}
    for t in range(hcnt):
        base = hstart + t * _ROSTER_HLPR_STRIDE
        if base + 384 > len(rosters_bin):
            break
        nums = struct.unpack_from(">95I", rosters_bin, base + 4)
        for pnum in nums:
            if pnum == 0:
                continue
            if 0 <= t <= 29:
                direct.setdefault(pnum, t)
            elif t in (32, 33):
                legends.setdefault(pnum, t)
            elif t in _MINOR_TO_MLB_TEAM:
                minors.setdefault(pnum, _MINOR_TO_MLB_TEAM[t])

    out = {}
    out.update(minors)
    out.update(legends)
    out.update(direct)
    return out


def _rarity_from_ovr(ovr):
    if ovr >= 93:
        return 4  # Diamond
    if ovr >= 85:
        return 3  # Gold
    if ovr >= 78:
        return 2  # Silver
    if ovr >= 70:
        return 1  # Bronze
    return 0  # Common


def load_roster_players(zip_path):
    """Parse real MLB 15 players from local live_roster.zip (PLAYERS_PS3.BIN BE53).

    Returns [] cleanly if the archive is absent or uses a synthetic test payload.
    """
    if not zip_path:
        return []
    zp = Path(zip_path)
    if not zp.is_file():
        return []
    try:
        with zipfile.ZipFile(zp, "r") as zf:
            if "roster.dat" not in zf.namelist():
                return []
            raw = zf.read("roster.dat")
    except (OSError, zipfile.BadZipFile):
        return []

    if len(raw) < 12:
        return []
    s1, s2 = struct.unpack_from(">II", raw, 0)
    if 12 + s1 > len(raw):
        return []
    players = raw[12:12 + s1]
    rosters_bin = raw[12 + s1:12 + s1 + s2] if 12 + s1 + s2 <= len(raw) else b""
    team_map = _parse_roster_team_map(rosters_bin)

    prof_tag = players.find(b"[DATA]PLR_PROFS\x00")
    if prof_tag == -1 or prof_tag + 26 > len(players):
        return []
    prof_cnt = struct.unpack_from(">I", players, prof_tag + 22)[0]
    prof_start = prof_tag + 26
    if prof_start + prof_cnt * _PLR_PROF_STRIDE > len(players):
        return []

    att_tag = players.find(b"PLR_ATT\x00", prof_start)
    if att_tag == -1 or att_tag + 20 > len(players):
        return []
    att_cnt = struct.unpack_from(">I", players, att_tag + 16)[0]
    att_start = att_tag + 20
    if att_cnt < prof_cnt or att_start + prof_cnt * _PLR_ATT_STRIDE > len(players):
        return []

    out = []
    seen_ids = set()
    for i in range(prof_cnt):
        b = prof_start + i * _PLR_PROF_STRIDE
        u0 = struct.unpack_from(">I", players, b)[0]
        up4 = struct.unpack_from(">I", players, b + 16)[0]
        sp = struct.unpack_from(">i", players, b + 24)[0]
        first = players[b + 36:b + 52].split(b"\x00", 1)[0].decode("latin1").strip()
        last = players[b + 52:b + 68].split(b"\x00", 1)[0].decode("latin1").strip()
        if not first and not last:
            continue
        pos_code = (sp >> 11) & 0xF
        if pos_code > 8:
            continue
        online_id = struct.unpack_from(">I", players, b + 107)[0]
        # Skip generated minor-league filler players (online_id == 0)
        if online_id == 0:
            continue
        # func_004D3680 (ActionShot cache) matches 16-bit PLAYER_ID (+28), NOT 32-bit ONLINE_ID (+107)!
        player_id = struct.unpack_from(">H", players, b + 28)[0]
        roster_pid = int(player_id) if player_id > 0 else (i + 1)
        if roster_pid in seen_ids:
            continue
        seen_ids.add(roster_pid)

        is_pitcher = (pos_code == 0)
        role_code = (sp >> 8) & 0x7
        role = _ROLE_NAMES.get(role_code, "RP") if is_pitcher else ""
        pos = _POS_NAMES[pos_code]
        jersey = ((up4 >> 25) & 0x7F) or 1
        bats = {0: "R", 1: "L", 2: "S"}.get((u0 >> 7) & 3, "R")
        throws = "L" if (up4 & 1) else "R"
        team_id = team_map.get(i + 1, 30)
        actionshot_handle = f"{_clean_actionshot_part(last)}_{_clean_actionshot_part(first)}"

        ab = att_start + i * _PLR_ATT_STRIDE
        ovr = max(40, min(99, int(players[ab + 3])))
        con_l = max(1, min(99, int(players[ab + 4])))
        con_r = max(1, min(99, int(players[ab + 5])))
        pow_l = max(1, min(99, int(players[ab + 6])))
        pow_r = max(1, min(99, int(players[ab + 7])))
        speed = max(1, min(99, int(players[ab + 15])))
        arm_str = max(1, min(99, int(players[ab + 18])))
        arm_acc = max(1, min(99, int(players[ab + 19])))
        fielding = max(1, min(99, int(players[ab + 20])))
        reaction = max(1, min(99, int(players[ab + 21])))
        rarity = _rarity_from_ovr(ovr)

        out.append({
            "id": roster_pid,
            "item_id": roster_pid,
            "type_id": 0,
            "roster_player_id": roster_pid,
            "online_id": int(online_id),
            "name": f"{first} {last}".strip(),
            "first_name": first,
            "last_name": last,
            "position": pos,
            "display_position": role if is_pitcher else pos,
            "role": role,
            "is_pitcher": 1 if is_pitcher else 0,
            "ovr": ovr,
            "rank": ovr,
            "rarity_id": rarity,
            "team_id": team_id,
            "mlb_team_id": team_id,
            "original_team_id": team_id,
            "actionshot_handle": actionshot_handle,
            "has_actionshot": True,
            "i_am_legend": (team_id in (32, 33)),
            "jersey_number": jersey,
            "bats": bats,
            "throws": throws,
            "contact_right": con_r,
            "contact_left": con_l,
            "power_right": pow_r,
            "power_left": pow_l,
            "speed": speed,
            "arm_strength": arm_str,
            "arm_accuracy": arm_acc,
            "fielding_ability": fielding,
            "reaction_time": reaction,
            "sell_price": max(25, 100 * max(1, rarity)),
        })
    return out


class RosterStore:
    def __init__(self, source_dir=None):
        self.source_dir = Path(source_dir).resolve() if source_dir else None
        self.files = {}
        self._players = None
        if self.source_dir and self.source_dir.is_dir():
            self.scan()

    def scan(self):
        self.files.clear()
        self._players = None
        if not self.source_dir or not self.source_dir.is_dir():
            return
        for entry in sorted(self.source_dir.iterdir()):
            if not entry.is_file():
                continue
            digest = hashlib.md5(entry.read_bytes()).hexdigest()
            self.files[entry.name] = {
                "path": entry,
                "name": entry.name,
                "size": entry.stat().st_size,
                "md5": digest,
            }

    def load_players(self):
        """Return cached list of real MLB 15 players from local live_roster.zip."""
        if self._players is None:
            info = self._pick_live_roster()
            self._players = load_roster_players(info["path"]) if info else []
        return self._players

    def get_file(self, name):
        safe_name = Path(name).name
        if safe_name != name:
            return None
        return self.files.get(safe_name)

    def _pick_live_roster(self):
        if "live_roster.zip" in self.files:
            return self.files["live_roster.zip"]
        for name, info in self.files.items():
            if name.lower().endswith(".zip") and "retire" not in name.lower():
                return info
        for name, info in self.files.items():
            if not name.lower().endswith(".xml") and "retire" not in name.lower():
                return info
        return None

    def _pick_retirement(self):
        if "retirements.xml" in self.files:
            return self.files["retirements.xml"]
        for name, info in self.files.items():
            if "retire" in name.lower():
                return info
        return None

    def manifest_xml(self, base_url, kind="latest"):
        if kind == "retirement":
            info = self._pick_retirement()
            if info is None:
                return ""
            return elem("content_update", {
                "uuid": str(uuid.UUID(info["md5"])),
                "content_url": f"{base_url.rstrip('/')}/content/{info['name']}",
            })

        info = self._pick_live_roster()
        if info is None:
            return ""
        return elem("content_update", {
            "id": 1,
            "name": "MLB 15 Local Live Roster",
            "description": "Local disc roster pack (BCUS00236)",
            "uuid": str(uuid.UUID(info["md5"])),
            "created_at": "2015-03-31T00:00:00-07:00",
            "data_md5": info["md5"],
            "content_url": f"{base_url.rstrip('/')}/content/{info['name']}",
        })
