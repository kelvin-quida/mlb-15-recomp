"""Route dispatcher covering all 319 MLB 15 PS3 service routes."""

import datetime
import hashlib
import uuid

from dd import check_daily_login_xml, get_xi_cpu_team, handle_dd_route, load_catalog_items, load_item_metadata_xml
from xml_proto import MLB15_DEFAULT_FLS_KEY, bounded_int, elem, envelope, xml_text

# Complete set of dotted service routes discovered in BCUS00236 EBOOT.elf.
KNOWN_ROUTES = frozenset({
    "announcement.list",
    "arena_achievements.view", "arena_achievements.view_patches",
    "arena_audio.view",
    "arena_buy_stadiums.buy_stadium", "arena_buy_stadiums.unlocked_stadiums", "arena_buy_stadiums.view_stadiums",
    "arena_collection.calculate", "arena_collection.reward_me", "arena_collection.view",
    "arena_game.details", "arena_game.extra_innings", "arena_game.summary",
    "arena_home.panels",
    "arena_lineup.assign_player", "arena_lineup.swap_defensive_position", "arena_lineup.view",
    "arena_pitching_rotation.assign_player", "arena_pitching_rotation.view",
    "arena_player.activate", "arena_player.create_dd_player", "arena_player.create_picks",
    "arena_player.equip_item", "arena_player.feed", "arena_player.feed_cards",
    "arena_player.release", "arena_player.unequip_item", "arena_player.update_appearances",
    "arena_player.update_batting_lineups", "arena_player.update_pitching_rotations",
    "arena_player.update_stats", "arena_player.view_card", "arena_player.view_card_hof",
    "arena_player.view_items", "arena_player.view_roster",
    "arena_player_training.add_pitch", "arena_player_training.execute",
    "arena_player_training.view_pitches", "arena_player_training.view_players",
    "arena_player_training.view_training_info",
    "arena_squad.assign_player", "arena_squad.generate_lineup", "arena_squad.swap_player",
    "arena_squad.swap_position", "arena_squad.view_inventory", "arena_squad.view_lineup",
    "arena_team.clear", "arena_team.create", "arena_team.edit_team", "arena_team.entitlement",
    "arena_team.find_xi_teams", "arena_team.update_uniform", "arena_team.upload_creation",
    "arena_team.validate_first_page", "arena_team.view", "arena_team.view_budget",
    "arena_team.view_by_team", "arena_team.view_player", "arena_team.view_uniform",
    "arena_team_stats.view",
    "challenge.current", "challenge.post_stats", "challenge.view_leaderboard",
    "cloud_save.create", "cloud_save.destroy", "cloud_save.list", "cloud_saves.total",
    "content_update.latest", "content_update.latest_retirement",
    "dlc_item.buy", "dlc_item.purchase_complete", "dlc_item.view",
    "document.list", "document.show", "document.view_by_title",
    "events.open_events", "events.overview", "events.total_pages",
    "game.vcount", "game_archive.history", "game_log.create", "game_log.view", "game_option.view",
    "game_player.checkin", "game_player.concede", "game_player.concede_on",
    "game_player.create_game_and_join_server", "game_player.create_game_and_join_server_cpu",
    "game_player.disconnect_on", "game_player.divergence", "game_player.finish",
    "game_player.forfeit", "game_player.forfeit_on", "game_player.friendly_quit",
    "game_player.friendly_quit_on", "game_player.post_stats", "game_player.quit",
    "game_player.quit_on", "game_status.create",
    "high_priority_news_updates.view",
    "hrd.my_stats", "hrd.post_stats", "hrd.view_stats", "hrd.view_stats_friends",
    "inventory.check_for_rewards", "inventory.open_pack", "inventory.view",
    "inventory.view2", "inventory.view_packs",
    "items.total_pages",
    "leaderboard.current_mlb_team_id", "leaderboard.dynamic_position_filter",
    "leaderboard.friends_view", "leaderboard.page", "leaderboard.team_page",
    "leaderboard.total_pages", "leaderboard.total_team_pages", "leaderboard.view",
    "league.advance_season", "league.advance_season_options", "league.advance_series",
    "league.available_teams", "league.create", "league.details", "league.edit_division_name",
    "league.edit_league_name", "league.list", "league.mine", "league.reassign_commissioner",
    "league.round_status", "league.start", "league.upload_roster", "league.view_create",
    "league.view_settings",
    "league_advancement_status.update", "league_advancement_status.view",
    "league_award.view", "league_bulletin_board.create", "league_bulletin_board.destroy",
    "league_bulletin_board.view", "league_coach.fire", "league_coach.hire", "league_coach.view",
    "league_contract.offer", "league_contract.view", "league_contract.view_player",
    "league_contract.withdraw", "league_draft.check_status", "league_draft.draft_player",
    "league_draft.list", "league_draft.list_amateurs", "league_draft.queue_add_player",
    "league_draft.queue_remove_player", "league_draft.queue_swap_players",
    "league_draft.set_auto_draft", "league_draft.view", "league_event.view",
    "league_free_agent_pool.list", "league_free_agent_pool.release", "league_free_agent_pool.sign",
    "league_game.cancel", "league_game.details", "league_game.next_game", "league_game.reset",
    "league_game.resolve", "league_game.sim_game", "league_game.start", "league_hof.view",
    "league_invite.create", "league_invite.league_view", "league_invite.reject",
    "league_invite.revoke", "league_invite.view", "league_leader.view",
    "league_lineup.assign_player", "league_lineup.swap_defensive_position", "league_lineup.view",
    "league_panel.view", "league_pitching_rotation.assign_player", "league_pitching_rotation.view",
    "league_player.change_division", "league_player.release", "league_player.view",
    "league_player.view_card", "league_player.view_injuries", "league_player.view_roster",
    "league_player_stat.update", "league_player_stat.view", "league_retirement.view",
    "league_role.list", "league_role.set_roles", "league_schedule.preview", "league_schedule.view",
    "league_scout.change_orders", "league_scout.fire", "league_scout.hire", "league_scout.view",
    "league_scout.view_players", "league_scout.view_prospect_info",
    "league_setting.update", "league_setting.view", "league_setting.view_game_options",
    "league_slider.download", "league_slider.update", "league_slider.view",
    "league_team.assign_slot", "league_team.drop", "league_team.fix_roster",
    "league_team.fix_rotation_and_lineups", "league_team.join", "league_team.quit",
    "league_team.swap_slots", "league_team.toggle_all", "league_team.update_settings",
    "league_team.view", "league_team.view_settings", "league_team.view_users",
    "league_team_ranking.view", "league_team_stat.view",
    "league_trade.accept", "league_trade.cancel", "league_trade.list", "league_trade.propose",
    "league_trade.reject", "league_trade.view", "league_trade.vote",
    "league_trade_block.change_stance", "league_trade_block.set_player_block",
    "league_trade_block.update_view", "league_trade_block.view",
    "league_training.change_training", "league_training.view",
    "live_games.games", "live_games.hotbar", "live_games.lineup", "live_games.tickers",
    "lobby_channel.list_with_my_league_rooms", "lobby_channel.show",
    "lobby_channel_player.join", "lobby_channel_player.list", "lobby_channel_player.quit",
    "lobby_channels.page", "lobby_channels.total_pages",
    "location.vcount",
    "marketplace.cancel_order", "marketplace.sales_tax", "marketplace.submit_order",
    "marketplace.view", "marketplace.view_completed_orders", "marketplace.view_listing",
    "marketplace.view_my_orders",
    "mlb_login.check_daily", "mlb_login.login", "mlb_login.post_update",
    "mlb_master.debug_operation", "mlb_players.original_teams", "mlb_players.vscpu_values",
    "orders.total_pages", "pitcher_rotation_energy.update", "pitcher_rotation_energy.view",
    "player.batch_lookup", "player.batch_lookup_for_challenge", "player.hotbar_lookup_for_challenge",
    "player.info", "player.info_for_challenge", "player.is_pitcher", "player.vote",
    "player_complaint.create", "player_complaint.reasons",
    "player_creation.create", "player_creation.destroy", "player_creation.download",
    "player_creation.list", "player_creation.vcount", "player_creation_rating.create",
    "player_profile.last_login", "player_profile.skill_level_name", "player_profile.team_id",
    "player_profile.update", "player_profile.username", "player_profile.view",
    "playnow_settings.view", "policy.accept", "policy.view",
    "rss_item.hotbar_top_headlines", "rss_item.show", "rss_item.top_headlines",
    "rss_item.top_headlines_by_provider", "rss_provider.vcount",
    "rtts.update_stats", "rtts.view_stats",
    "server.get_ping_server", "session.ping",
    "sub_leaderboard.friends_view", "sub_leaderboard.view",
    "team.vcount", "twitter.player_feeds", "twitter.team_feeds",
    "uc_challenge.browse_options", "uc_challenge.check_fees", "uc_challenge.completed",
    "uc_challenge.create", "uc_challenge.destroy", "uc_challenge.download", "uc_challenge.flag",
    "uc_challenge.get_leaderboard_payouts", "uc_challenge.list", "uc_challenge.rate",
    "uc_challenge.start", "uc_challenge.tag_list", "uc_challenge.update_stats",
    "uc_challenge.vcount", "uc_challenge.view_stats", "uc_challenge_rating.create",
    "universal_profile.player_id", "universal_profile.update", "universal_profile.update_lite",
    "universal_profile.username", "universal_profile.view",
})


class Router:
    """Dispatches MLB 15 service routes to handlers and logs unhandled ones."""

    def __init__(self, profile, rosters, port, fls_port=None, log=print):
        self.profile = profile
        self.rosters = rosters
        self.port = port
        self.fls_port = fls_port if fls_port is not None else (port + 1)
        self.log = log
        self.session_uuid = str(uuid.uuid4())
        self.private_key = MLB15_DEFAULT_FLS_KEY
        self.catalog_items = load_catalog_items(rosters.source_dir if rosters else None)
        self.item_metadata_xml = load_item_metadata_xml(rosters.source_dir if rosters else None)
        self.roster_players = rosters.load_players() if rosters else []

    def base_url(self):
        return f"http://127.0.0.1:{self.port}"

    def _content_urls_xml(self):
        base = self.base_url().rstrip("/")
        return elem(
            "content_urls",
            children=(
                elem("content_url", {"name": "arena_teams"}, text=f"{base}/arena_teams_data/")
                + elem("content_url", {"name": "cloud_saves"}, text=f"{base}/cloud_saves_data/")
            ),
        )

    def _login_xml(self, params):
        self.profile.touch_login()
        now = datetime.datetime.now(datetime.timezone.utc)
        exp = (now + datetime.timedelta(hours=24)).strftime("%Y-%m-%dT%H:%M:%SZ")
        sig = hashlib.sha256(f"{self.session_uuid}:{self.profile.player_id}".encode()).hexdigest()

        login_data = elem("login_data", {
            "player_id": self.profile.player_id,
            "player_name": self.profile.username,
            "username": self.profile.username,
            "has_team": 1 if self.profile.has_team() else 0,
        })
        fls_data = elem("fls_data", {
            "server_address": "127.0.0.1",
            "server_port": self.fls_port,
            "server_private_key": self.private_key,
            "ticket_session_uuid": self.session_uuid,
            "ticket_signature": sig,
            "ticket_player_id": self.profile.player_id,
            "ticket_username": self.profile.username,
            "ticket_expiration_date": exp,
            "timezone": "UTC",
            "favorite_team_id": self.profile.data.get("favorite_team_id", 1),
            "telemetry_session_id": self.session_uuid,
        })
        return login_data + fls_data + self._content_urls_xml() + elem("textures")

    def _player_profile_xml(self):
        return elem("player_profile", {
            "id": self.profile.player_id,
            "player_id": self.profile.player_id,
            "username": self.profile.username,
            "team_id": self.profile.data.get("favorite_team_id", 1),
            "skill_level_name": "All-Star",
            "last_login": self.profile.data.get("last_login", ""),
            "rating": self.profile.data.get("rating", 1500),
            "elo": self.profile.data.get("rating", 1500),
            "wins": self.profile.data.get("wins", 0),
            "losses": self.profile.data.get("losses", 0),
            "stubs": self.profile.stubs,
            "tickets": self.profile.tickets,
            "collection_boost": "0.0",
        })

    def _universal_profile_xml(self):
        universal_profile_el = elem("universal_profile", {
            "player_id": self.profile.player_id,
            "username": self.profile.username,
            "rating": self.profile.data.get("rating", 1500),
            "currency": self.profile.stubs,
            "client_currency_wallet_purchased": 0,
            "client_currency_wallet_earned": self.profile.stubs,
            "xp": 0,
            "level": 1,
            "level_prog": 0,
            "cur_level_xp": 0,
            "next_level_xp": 1000,
        })
        screens = self.profile.get_tutorial_screens()
        screen_children = "".join(elem("screen", {"name": name}) for name in screens)
        tutorial_screens_el = elem("tutorial_screens", children=screen_children)
        return (
            universal_profile_el
            + tutorial_screens_el
            + elem("last_five_games")
            + elem("tendency_games")
            + elem("player_history")
            + elem("new_tags")
        )

    def dispatch(self, route, params, files):
        """Return (xml_bytes, handled_bool)."""
        if not route:
            return envelope(""), False

        # --- Auth & session ---
        if route == "mlb_login.login":
            return envelope(self._login_xml(params)), True
        if route == "mlb_login.post_update":
            return envelope(self._player_profile_xml() + self._content_urls_xml() + elem("textures")), True
        if route == "mlb_login.check_daily":
            return envelope(
                check_daily_login_xml(
                    self.profile,
                    roster_players=self.roster_players,
                    catalog_items=self.catalog_items,
                )
            ), True
        if route == "session.ping":
            return envelope(elem("session", {"alive": 1, "status": "ok"})), True
        if route == "server.get_ping_server":
            return envelope(elem("ping_server", {"address": "127.0.0.1", "port": self.port})), True

        # --- Startup policies, announcements & content updates ---
        if route == "policy.view":
            accepted = 1 if self.profile.data.get("policy_accepted", True) else 0
            return envelope(elem("policy", {"policy_type": params.get("policy_type", "EULA"), "is_accepted": accepted})), True
        if route == "policy.accept":
            self.profile.data["policy_accepted"] = True
            self.profile.save()
            return envelope(elem("policy", {"policy_type": params.get("policy_type", "EULA"), "is_accepted": 1})), True
        if route == "announcement.list":
            msg = elem("announcement", {
                "id": 1,
                "subject": "MLB 15 Local Server",
                "title": "MLB 15 Local Server",
            }, text="Connected to local loopback server (BCUS00236).")
            return envelope(elem("announcement_list", {"count": 1}, msg)), True
        if route == "high_priority_news_updates.view":
            return envelope(elem("news", {"count": 0})), True
        if route == "content_update.latest":
            cu_type = str(params.get("content_update_type", "")).upper()
            kind = "retirement" if "RETIRE" in cu_type else "latest"
            return envelope(self.rosters.manifest_xml(self.base_url(), kind)), True
        if route == "content_update.latest_retirement":
            return envelope(self.rosters.manifest_xml(self.base_url(), "retirement")), True
        if route in ("playnow_settings.view", "game_option.view"):
            return envelope(elem("playnow_settings")), True

        # --- Player / universal profiles ---
        if route == "player_profile.view":
            return envelope(self._player_profile_xml()), True
        if route == "player_profile.update":
            if "favorite_team_id" in params:
                self.profile.data["favorite_team_id"] = bounded_int(params["favorite_team_id"], 1)
                self.profile.save()
            return envelope(self._player_profile_xml()), True
        if route == "player_profile.username":
            return envelope(elem("player_profile", {"username": self.profile.username})), True
        if route == "player_profile.team_id":
            return envelope(elem("player_profile", {"team_id": self.profile.data.get("favorite_team_id", 1)})), True
        if route == "player_profile.skill_level_name":
            return envelope(elem("player_profile", {"skill_level_name": "All-Star"})), True
        if route == "player_profile.last_login":
            return envelope(elem("player_profile", {"last_login": self.profile.data.get("last_login", "")})), True

        if route.startswith("universal_profile."):
            if route == "universal_profile.view":
                xi = get_xi_cpu_team(params.get("player_id"))
                if xi is not None:
                    opp_el = elem("universal_profile", {
                        "player_id": xi["player_id"],
                        "username": xi["team_user"],
                        "rating": xi["team_rating"],
                        "currency": 0,
                        "client_currency_wallet_purchased": 0,
                        "client_currency_wallet_earned": 0,
                        "xp": 0,
                        "level": 1,
                        "level_prog": 0,
                        "cur_level_xp": 0,
                        "next_level_xp": 1000,
                    })
                    return envelope(
                        opp_el
                        + elem("tutorial_screens")
                        + elem("last_five_games")
                        + elem("tendency_games")
                        + elem("player_history")
                        + elem("new_tags")
                    ), True
            if route in ("universal_profile.update", "universal_profile.update_lite"):
                raw_data = params.get("data")
                if not raw_data and files and "data" in files:
                    raw_data = files["data"].get("data")
                if raw_data:
                    self.profile.merge_tutorial_screens_from_xml(raw_data)
            return envelope(self._universal_profile_xml()), True

        # --- Diamond Dynasty & related ---
        dd_inner = handle_dd_route(
            route,
            self.profile,
            params,
            files,
            catalog_items=self.catalog_items,
            roster_players=self.roster_players,
            item_metadata_xml=self.item_metadata_xml,
        )
        if dd_inner is not None:
            return envelope(dd_inner), True

        # --- Cloud saves ---
        if route == "cloud_save.list":
            saves = self.profile.data.get("cloud_saves", [])
            rows = "".join(elem("cloud_save", s) for s in saves)
            return envelope(elem("cloud_saves", {"count": len(saves)}, rows)), True
        if route == "cloud_saves.total":
            return envelope(elem("cloud_saves", {"total": len(self.profile.data.get("cloud_saves", []))})), True
        if route in ("cloud_save.create", "cloud_save.destroy"):
            return envelope(elem("cloud_save", {"status": "ok"})), True

        # --- Community / Leagues / Leaderboards / Challenges / News feeds ---
        if route in KNOWN_ROUTES:
            root_tag = xml_text(route.split(".")[0], 32)
            return envelope(elem(root_tag, {"count": 0, "total_pages": 0})), True

        return envelope(""), False
