"""Which checks the half-hourly pass runs. Extracted from checker.py on 2026-12-26."""

# Queue-only subset. The half-hourly `--queue-only` run ingests Telegram
# updates (so GM reply-to clears register promptly) and refreshes the GM
# queue, without firing the other ~28 scheduled features every 30 minutes.
# The half-past pass. "Schedule post" is included because it advertises
# a :00/:30 cadence and shows a countdown to the next run - if it only
# refreshed hourly its timer would read as expired for half of every
# hour. It is one message replace, so it stays cheap enough for the
# lightweight pass. "Discord trackers" (2026-12-27) is a no-op unless the
# GM just posted one, and players are waiting on it.
QUEUE_CHECKS = ("Queue reminder", "Queue nudge", "Discord trackers", "Schedule post")
