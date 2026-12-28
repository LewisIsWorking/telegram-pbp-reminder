"""A Telegram message edit: it rewrites what the bot kept, and is never a new post (2026-10-06)."""

import helpers
from combat.tracker_discord import note_edit
from parsing.message import parse_message
from transcript.edits import apply_edit


def handle_edit(edited: dict, config: dict, state: dict, maps) -> None:
    """The transcript entry, and a turn tracker still waiting for Discord (2026-12-27)."""
    parsed = parse_message(edited, maps)
    if parsed:
        apply_edit(parsed, helpers.gm_ids_for_campaign(config, parsed["pid"]), config)
        note_edit(parsed, state)
