"""A transcript line names a player with their @handle (2026-12-08).

An AI reading the queue saw Avelik posted by "Joseph" and took that for a different person from @Granoborn, who
is the same Telegram account. Every line the transcripts feed (the GM queue, "Oldest waiting", the topic queues,
the PbP logs) now says "Joseph (@Granoborn)".
"""
from commands.queue_scan import _ENTRY_RE
from transcript.formatting import format_log_entry


def _parsed(**over):
    return {"user_name": "Joseph", "user_last_name": "", "username": "Granoborn", "user_id": "9",
            "msg_time_iso": "2026-12-03T08:14:50+00:00", "raw_text": "Avelik whispers.",
            "media_type": None, "caption": "", "message_id": 194093, "thread_id": 76799, **over}


def _header(entry: str) -> str:
    return entry.strip().splitlines()[0]


def test_a_player_with_a_username_is_named_with_it():
    assert _header(format_log_entry(_parsed(), set())).startswith("**Joseph (@Granoborn)** (2026-12-03 08:14:50)")


def test_a_player_with_no_username_keeps_their_name():
    assert _header(format_log_entry(_parsed(username=""), set())).startswith("**Joseph** (")


def test_a_last_name_comes_before_the_handle():
    entry = format_log_entry(_parsed(user_name="Ryo", user_last_name="Yamakawa", username="RyoYamakawa"), set())
    assert _header(entry).startswith("**Ryo Yamakawa (@RyoYamakawa)** (")


def test_a_gm_keeps_their_plain_name():
    entry = format_log_entry(_parsed(user_name="Path", user_last_name="Wars", username="PathWarsGM", user_id="1"), {"1"})
    assert _header(entry).startswith("**Path Wars** [GM] (")


def test_the_queue_reads_the_whole_name_back_with_a_character_too():
    for char in (None, "Avelik"):
        match = _ENTRY_RE.match(_header(format_log_entry(_parsed(), set(), char)))
        assert match and match.group(1) == "Joseph (@Granoborn)"
        assert match.group(4) == "194093"
