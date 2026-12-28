"""
Register bot command menus with Telegram.

Run once (or after adding new commands) to update the / menu.
Uses setMyCommands with two scopes:
  - all_group_chats: player-facing read commands
  - all_chat_administrators: full command set including GM tools

Usage:
  TELEGRAM_BOT_TOKEN=xxx python set_commands.py
"""

import os
import sys
import json
import time

import requests

# ⛔ This step runs BEFORE the inactivity checker in the same CI job, so
# an exception here skipped the whole hourly pass. That happened on
# 2026-12-13 16:26 (run 49134019911): one "Connection reset by peer"
# from Telegram on the second setMyCommands call killed the job. The
# menu is re-sent every run, so a miss costs nothing; a crash costs a
# run. Retry a few times, then report and move on, never raise.
_ATTEMPTS = 3
_BACKOFF_SECONDS = 2


EVERYONE_COMMANDS = [
    ("help", "Show all bot commands"),
    ("status", "Campaign status overview"),
    ("campaign", "Detailed campaign report"),
    ("overview", "All campaigns at a glance"),
    ("mystats", "Your personal stats"),
    ("party", "Party roster and activity"),
    ("whosturn", "Who hasn't acted in combat"),
    ("combatlog", "Combat round history"),
    # 🗺️ Moved from the GM list 2026-11-18: any player whose token is on the map may look.
    ("map", "Battle map, as your character sees it"),
    ("catchup", "What happened since you left"),
    ("recap", "Recent transcript entries"),
    ("summary", "Campaign summary dashboard"),
    ("activity", "Posting patterns and peak times"),
    ("profile", "Cross-campaign player lookup"),
    ("notes", "View campaign notes"),
    ("quests", "View active quests"),
    ("pins", "View pinned moments"),
    ("lootlist", "View party loot"),
    ("npcs", "View NPC roster"),
    ("conditions", "View active conditions"),
    ("hp", "View HP tracker"),
    ("clocks", "View progress clocks"),
    ("showvote", "View current vote"),
    ("showtimer", "View active timer"),
    ("dc", "PF2e DC lookup by level"),
    ("roll", "Roll dice (e.g. /roll 2d20kh+5)"),
    ("away", "Mark yourself as away"),
    ("available", "Set your posting days (e.g. mon wed fri)"),
    ("back", "Clear your away status"),
    ("boons", "View your POTW boons"),
    ("boonsall", "View all your boons"),
    # "chooseboon" entry removed 2026-05-11 - boon selection moved to the website.
    ("pick", "Vote in an active poll"),
    ("search", "Search Archives of Nethys"),
    ("reactions", "Reaction stats for a campaign"),
    ("timeline", "Cross-campaign event timeline"),
    ("waiting", "See what the GM owes you"),
    ("session", "Current session number"),
    ("health", "Campaign health dashboard"),
    ("queuestats", "GM reply stats and productivity"),
    ("registry", "All players who have played in this campaign"),
    ("roster", "Campaign player counts and join/leave history"),
    # Recruitment venue rotation, added 2026-08-20. Read-only pair here,
    # the two that write are in GM_COMMANDS below.
    ("recruitads", "Where to advertise today, and each venue's rules"),
    ("recruityield", "Which venues have actually produced players"),
]

GM_COMMANDS = [
    ("gm", "GM dashboard overview"),
    # Added 2026-08-20. GM-only because they move the yield figures that
    # decide where recruitment effort goes next.
    ("recruitposted", "Record that the advert went up at a venue"),
    ("recruitjoined", "Credit a new player to the venue they came from"),
    ("rostercampaigns", "Per-campaign full breakdown for every campaign"),
    ("rosterplayers", "Cross-campaign player table with at-risk markers"),
    ("rosterall", "Full roster + at-risk + recent joiners/leavers"),
    ("queue", "Unreplied player messages"),
    ("pause", "Pause inactivity tracking"),
    ("resume", "Resume inactivity tracking"),
    ("scene", "Mark a scene in transcript"),
    ("event", "Log a story event to the timeline"),
    ("setchar", "Set a player's character name: /setchar @user Name"),
    ("note", "Add a campaign note"),
    ("delnote", "Delete a campaign note"),
    ("quest", "Add a quest"),
    ("done", "Mark a quest complete"),
    ("delquest", "Delete a quest"),
    ("pin", "Pin a story moment"),
    ("delpin", "Delete a pin"),
    ("loot", "Add loot item"),
    ("delloot", "Remove loot item"),
    ("npc", "Add an NPC"),
    ("delnpc", "Remove an NPC"),
    ("condition", "Add a condition/buff/debuff"),
    ("endcondition", "Remove a condition"),
    ("clearconditions", "Clear all conditions"),
    ("combat", "Start combat tracking"),
    ("next", "Advance combat phase"),
    ("endcombat", "End combat tracking"),
    ("enemies", "Set enemy roster"),
    ("clock", "Create a progress clock"),
    ("tick", "Advance a clock"),
    ("untick", "Reverse a clock tick"),
    ("delclock", "Delete a clock"),
    ("vote", "Start a vote/poll"),
    ("endvote", "End vote and show results"),
    ("timer", "Set a response timer"),
    ("canceltimer", "Cancel active timer"),
    ("markdone", "Clear queue entries: /markdone [N|msg_id|combat|@player|all]"),
    ("kick", "Remove player from tracking"),
    ("addplayer", "Add player to tracking"),
]


def _fmt(commands: list[tuple[str, str]]) -> list[dict]:
    return [{"command": cmd, "description": desc} for cmd, desc in commands]


def _set_scope(api: str, commands: list[dict], scope: str) -> dict | None:
    """setMyCommands for one scope. Returns Telegram's reply, or None
    when every attempt hit a network error or an unreadable body."""
    for attempt in range(1, _ATTEMPTS + 1):
        try:
            resp = requests.post(f"{api}/setMyCommands", json={
                "commands": commands, "scope": {"type": scope},
            }, timeout=30)
            return resp.json()
        except (requests.RequestException, ValueError) as error:
            print(f"setMyCommands ({scope}) attempt {attempt}/{_ATTEMPTS} "
                  f"failed: {error}")
            if attempt < _ATTEMPTS:
                time.sleep(_BACKOFF_SECONDS * attempt)
    print(f"Gave up on the {scope} command menu this run; "
          f"the next run sends it again.")
    return None


def set_commands(token: str) -> None:
    api = f"https://api.telegram.org/bot{token}"

    # Scope 1: all group members see player commands
    data = _set_scope(api, _fmt(EVERYONE_COMMANDS), "all_group_chats")
    if data and data.get("ok"):
        print(f"Set {len(EVERYONE_COMMANDS)} commands for all group members")
    else:
        print(f"FAILED (group): {data}")

    # Scope 2: group admins see full command set (player + GM)
    all_cmds = EVERYONE_COMMANDS + GM_COMMANDS
    data = _set_scope(api, _fmt(all_cmds), "all_chat_administrators")
    if data and data.get("ok"):
        print(f"Set {len(all_cmds)} commands for group admins")
    else:
        print(f"FAILED (admin): {data}")

    # Clear default scope (DMs etc) - bot is group-only
    data = _set_scope(api, [], "default")
    if data and data.get("ok"):
        print("Cleared default scope (DMs)")

    print("Done!")


if __name__ == "__main__":  # pragma: no cover
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "")
    if not token:
        print("Set TELEGRAM_BOT_TOKEN environment variable")
        sys.exit(1)
    set_commands(token)
