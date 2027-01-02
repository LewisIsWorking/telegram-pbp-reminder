"""The state schema: which keys exist, and which partition file holds each.

Extracted from ``state.py`` on 2026-08-15, which had reached 225 lines.
Pure data, no I/O - ``state.py`` stays the load/save coordinator and this
file answers "what is state made of".

⚠️ **A key absent from PARTITIONS is silently discarded on every save.**
``_save_to_files`` writes ``{k: state[k] for k in keys if k in state}`` per
partition, so an unlisted key never errors, never warns, and is simply gone
next run. That cost two days of duplicate schedule posts in 4.54.x and is
now guarded by ``test_state_keys_are_declared``.
"""

# ── Partition map ─────────────────────────────────────────────────────────────
# Keys not listed here (e.g. _config_cache) are transient and not persisted.

PARTITIONS: dict[str, list[str]] = {
    "live": [
        "offset", "topics", "last_alerts", "last_roster", "last_potw",
        "last_pace", "last_anniversary", "combat", "combat_maps", "last_leaderboard",
        "last_roster_nudge", "last_roster_snapshot", "gm_escalation",
        "last_recruitment_check", "last_archived_week", "celebrated_streaks",
        "celebrated_milestones", "last_weekly_digest", "last_daily_tip",
        "used_tip_indices", "last_pace_drop_check", "dying_alerts_sent",
        "last_campaign_table", "session_poll", "last_state_backup",
        "last_queue_daily", "last_queue_fingerprint", "queue_nudged",
        "paused_campaigns", "current_scenes", "poll_unknown_voters",
        "last_week_welcome", "last_queue_daily_slots", "swimming_poll",
        "queue_scan_floor", "last_diagnostic", "last_queue_pin_id",
        "queue_post_count", "gm_queue_history",
        # ⛔ Added 2026-09-13 with the queue's edit-in-place refresh, and
        # caught by test_state_keys_are_declared before it shipped. Undeclared,
        # it would be discarded on every save, so every run would find no
        # remembered texts, re-send unchanged messages, get "not modified",
        # and repost: the hourly-repost bug back again, with all the unit
        # tests passing because they never save.
        "gm_queue_texts",
        # When the queue was last checked and is next due, for the website's
        # countdown (scheduled/queue_refresh.py: record_clock).
        "gm_queue_clock", "gm_queue_runs",  # runs: queue_run_log.py
        # 👀/✍ the bot has set on each queued post (scheduled/queue_reactions.py).
        # Undeclared, every run would re-send every reaction.
        "queue_reactions",
        # Consecutive quick queue re-checks (scheduled/queue_refire.py). Must be
        # declared: an undeclared key is discarded on save, the chain would
        # never count past 1, and MAX_CHAIN would never stop anything.
        "queue_refire_chain",
        # {pid: UK date} the "All caught up" notice last @'d a campaign
        # (scheduled/per_topic_caught_up.py). Undeclared, it would be forgotten
        # on save and every notice would ping the whole party again.
        "caught_up_pings",
        # Added 2026-08-11. These four were written by new features but
        # never listed here, so _save_to_files silently dropped them every
        # run (see the note at the top of this file: keys not listed are
        # transient). Three are idempotency guards, so losing them meant
        # the job re-fired on every 30-minute tick:
        #   potw_week           POTW would re-award all Monday
        #   last_potw_roundup   roundup would repost all Monday
        #   last_potw_countdown standings would repost all Thursday
        #   schedule_post_msg_id  schedule post could never delete its
        #                         predecessor, so it duplicated forever
        "potw_week", "last_potw_roundup", "last_potw_countdown",
        "schedule_post_msg_id",
        # Added 2026-08-17 with the move to the Nudge Bot Notifications
        # group. Records WHICH CHAT the current schedule post is in, so
        # the run that moves it deletes the old copy from the old chat
        # instead of aiming that id at the new one. Losing this key would
        # strand a schedule post in the GM queue topic permanently: past
        # 48h Telegram will not let the bot delete it at all.
        "schedule_post_chat_id",
        # Pre-existing losses found by the same audit, same mechanism.
        # last_pin_digest is the identical once-per-day shape: pin_report
        # does `if state.get("last_pin_digest") == today: return`, so
        # dropping it meant the daily digest reposted on every tick.
        "last_pin_digest", "last_pin_alert_ts", "poll_identified_voters",
        # Added 2026-08-15 for the recruit focus post. Both are required:
        # the msg_id so it can delete its predecessor, the timestamp so the
        # 24h gate survives a run. Omitting either reproduces the schedule
        # post bug exactly.
        "recruit_focus_msg_id", "last_recruit_focus",
        # Added 2026-08-17 with the move into each campaign's own chat
        # topic. Records WHEN the current advert went up, which the
        # 24h gate cannot answer - the gate says "may I post again",
        # this says "how old is the thing already up". Needed so a
        # stale "4 seats open" post is retired inside Telegram's 48h
        # delete window instead of stranding in a full campaign.
        "recruit_focus_at",
        # Every copy of the current advert as {chat_id, message_id}
        # (2026-08-18, the Nudge Bot Notifications mirror). A bare id
        # cannot hold two posts in two different chats, and the chat
        # is load-bearing: message ids are unique per chat, so the
        # mirror's id against the main group would miss or hit a
        # stranger. Dropping this key would strand the mirror copy.
        "recruit_focus_posts",
        # Added 2026-08-30 with the weekly community roster. Only a
        # timestamp: that post is never deleted, so there is no id to
        # keep. Losing this key would make the weekly gate see "never
        # run" on every tick and post the roster every hour.
        "last_community_roster",
        # Added 2026-10-21 with the weekly recruitment DM. The timestamp is
        # the weekly gate; the picks ({pid: iso}) are the tie-break, so the
        # campaign picked longest ago wins a tie. Undeclared, both would be
        # discarded on save and the GM would be DMed every hour.
        "last_weekly_recruit", "weekly_recruit_picks",
        # Added 2026-11-17: {pid: {count, since}}, when each campaign was
        # first seen at its current player count. The recruit pick's
        # tiebreak ("fewest players, for longest"). Undeclared, every
        # clock would restart on each run and the tiebreak would be
        # config order again.
        "recruit_count_since",
    ],
    "players": [
        "players", "removed_players", "left_notices", "player_registry", "player_history",
        "player_boons", "mvp_wins", "characters", "away",
        # /available - player-entered data that was being discarded.
        "availability",
        # Added 2026-10-08: anyone posting in the group outside a campaign
        # topic (players/group_members.py). COO reads it so they can link.
        "group_members",
        # Added 2026-10-20: unreplied count per run, for the queue post's
        # "Queue 17 -> 12 since yesterday" (scheduled/gm_post_rate.py).
        "gm_queue_size_log",
    ],
    "queue": [
        "queue_history", "queue_archive", "pending_potw_boons",
        "pending_hero_points",
    ],
    "activity": [
        "post_timestamps", "message_counts", "activity_hours",
        "activity_days", "word_counts", "session_counts", "session_last_day",
        "poll_history", "poll_results", "potw_history",
        "thread_message_counts",
        # Added 2026-11-23: GM silences, taken off players' 4-week clocks
        # (scheduled/gm_silence.py). Undeclared, it would be dropped on save.
        "gm_silences",
        # 2026-11-23: players/unsweep.py runs once; this marks it done.
        "gm_wait_unsweep_done",
    ],
    "trackers": [
        "clocks", "conditions", "hp_tracker", "loot", "npcs",
        "pins", "quests", "reactions", "timers", "votes",
        "campaign_notes",
        # /timeline - GM-entered entries that were being discarded.
        "timeline_events",
        # Recruitment venue rotation, added 2026-08-20. ⚠️ REQUIRED, not
        # optional. save() builds each partition as
        # {k: state[k] for k in keys if k in state}, so a key absent from
        # this list is DISCARDED on every save, with no error. Every
        # /recruitposted and /recruitjoined would look like it worked and
        # be gone by the next run, which is the same bug the
        # timeline_events note above records.
        "recruitment_log",
        # Added 2026-10-08: when each unlinked player was last told to link
        # COO (players/coo_link.py). Undeclared, every post would nudge again.
        "coo_link_nudges",
        # Added 2026-11-26: when the dual class guide was last sent per
        # topic and per player (players/dual_class_help.py). Undeclared,
        # the cooldown would be forgotten and every ask answered.
        "dual_class_help",
        # 🎭 When each campaign's scene was last checked for default tokens, and when each character was last named
        # (players/token_nudge.py). Undeclared, every run would read every scene and name everyone again.
        "token_nudges",
        # ⚔️ 2026-12-27: turn trackers not yet on Discord (combat/tracker_discord.py). Undeclared, one the server
        # was away for would never be sent.
        "discord_trackers",
    ],
}

DEFAULT_STATE: dict = {
    "offset": 0, "topics": {}, "last_alerts": {}, "players": {},
    "removed_players": {}, "left_notices": {}, "player_history": [], "message_counts": {}, "last_roster": {},
    "post_timestamps": {}, "last_potw": {}, "last_pace": {},
    "last_anniversary": {}, "combat": {}, "combat_maps": {}, "token_nudges": {}, "pending_potw_boons": {},
    "pending_hero_points": {},
    "last_leaderboard": None, "last_recruitment_check": {}, "last_roster_nudge": None, "last_roster_snapshot": None, "gm_escalation": {},
    # Trackers (written by in-game commands)
    "characters": {}, "away": {}, "paused_campaigns": {},
    "clocks": {}, "conditions": {}, "hp_tracker": {}, "loot": {},
    "npcs": {}, "pins": {}, "quests": {}, "reactions": {},
    "timers": {}, "votes": {}, "campaign_notes": {}, "current_scenes": {},
    "poll_history": {}, "poll_results": {}, "poll_unknown_voters": {},
    "potw_history": [], "last_week_welcome": None,
    "thread_message_counts": {},
    "last_queue_daily_slots": [], "swimming_poll": {},
    "queue_scan_floor": None, "last_diagnostic": None,
    "last_queue_pin_id": None, "queue_post_count": 0,
    "gm_queue_history": [], "gm_queue_texts": [], "gm_queue_clock": {}, "gm_queue_runs": [], "queue_refire_chain": 0, "caught_up_pings": {},
    "potw_week": {}, "last_potw_roundup": None,
    "last_potw_countdown": None, "schedule_post_msg_id": None,
    "schedule_post_chat_id": None,
    "last_pin_digest": None, "last_pin_alert_ts": "",
    "poll_identified_voters": {}, "availability": {}, "timeline_events": {},
    "recruit_focus_msg_id": None, "last_recruit_focus": None,
    "recruit_focus_at": None, "recruit_focus_posts": [],
    "last_community_roster": None,
    "last_weekly_recruit": None, "weekly_recruit_picks": {},
    "recruit_count_since": {},
}
