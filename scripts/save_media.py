"""Save the images players post, so GM tooling can read them from the repo.

Lewis, 2026-12-03: a cloud Claude drafting a GM reply could not see a
player's Recall Knowledge roll, because the transcript only says
``*[image]*``. The Telegram ``file_id`` rides along in a hidden tag
(see ``transcript/formatting.py``), but turning a file_id into bytes
needs the bot token and api.telegram.org, and cloud sessions have
neither. This job has both, so it fetches each tagged image once and
commits it next to the transcripts:

    data/media/<Campaign folder>/<message_id>.<ext>

The folder is the same one the transcript lives in, so a reader that
found ``msg#194236`` in ``data/pbp_logs/Doomsday_Funtime/2026-12.md``
opens ``data/media/Doomsday_Funtime/194236.jpg``.

Runs after the checker in CI. It must never fail the job: a missed
image is retried next run; a failed state push is not.

Only the current and previous month's transcripts are scanned, so old
history is not bulk-downloaded. ``--months N`` widens that by hand.
Each file_id gets ``MAX_ATTEMPTS`` tries (recorded in
``data/media/failed.json``) so a dead id stops costing a request.
"""

import argparse
import io
import json
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

import requests

_SCRIPTS_DIR = os.path.dirname(os.path.abspath(__file__))
if _SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, _SCRIPTS_DIR)

from transcript.formatting import FILE_TAG_RE  # noqa: E402

_ROOT = Path(__file__).resolve().parent.parent
LOGS_DIR = _ROOT / "data" / "pbp_logs"
MEDIA_DIR = _ROOT / "data" / "media"

API = "https://api.telegram.org"
MAX_PER_RUN = 40
MAX_ATTEMPTS = 3
# Telegram photos arrive as ~100-300 KB JPEGs. Anything bigger (a PNG
# sent as a file) is re-encoded so the repo does not grow by megabytes.
MAX_BYTES = 600_000
MAX_SIDE = 1600

_HEADER_RE = re.compile(r"^\*\*.+\)\s+msg#(\d+)(?:@\d+)?:\s*$")
_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".gif"}


def recent_logs(logs_dir: Path, months: int, now: datetime) -> list[Path]:
    """Transcript files for the last ``months`` calendar months."""
    wanted = set()
    y, m = now.year, now.month
    for _ in range(max(months, 1)):
        wanted.add(f"{y:04d}-{m:02d}.md")
        y, m = (y, m - 1) if m > 1 else (y - 1, 12)
    if not logs_dir.is_dir():
        return []
    return sorted(p for p in logs_dir.glob("*/*.md") if p.name in wanted)


def tagged_images(path: Path) -> list[tuple[int, str]]:
    """(message_id, file_id) for every tagged image in one transcript."""
    out = []
    msg_id = None
    for line in path.read_text(encoding="utf-8").splitlines():
        header = _HEADER_RE.match(line)
        if header:
            msg_id = int(header.group(1))
            continue
        if msg_id is None:
            continue
        tag = FILE_TAG_RE.search(line)
        if tag:
            out.append((msg_id, tag.group(1)))
            msg_id = None  # one image per message
    return out


def existing(folder: Path, msg_id: int) -> Path | None:
    if not folder.is_dir():
        return None
    for p in folder.glob(f"{msg_id}.*"):
        if p.suffix.lower() in _EXTS:
            return p
    return None


def shrink(data: bytes, ext: str) -> tuple[bytes, str]:
    """Re-encode an oversized image as a JPEG no wider than MAX_SIDE."""
    if len(data) <= MAX_BYTES:
        return data, ext
    try:
        from PIL import Image
        img = Image.open(io.BytesIO(data))
        img.thumbnail((MAX_SIDE, MAX_SIDE))
        buf = io.BytesIO()
        img.convert("RGB").save(buf, "JPEG", quality=85)
        return buf.getvalue(), ".jpg"
    except Exception as e:  # noqa: BLE001 - keep the original on any failure
        print(f"save_media: could not shrink ({e}); keeping original")
        return data, ext


def download(token: str, file_id: str, session=requests) -> tuple[bytes, str] | None:
    """Bytes and extension for a file_id, or None."""
    try:
        r = session.get(f"{API}/bot{token}/getFile",
                        params={"file_id": file_id}, timeout=30)
        body = r.json()
        if not body.get("ok"):
            print(f"save_media: getFile refused: {str(body)[:200]}")
            return None
        file_path = body["result"]["file_path"]
        r = session.get(f"{API}/file/bot{token}/{file_path}", timeout=60)
        if r.status_code != 200:
            print(f"save_media: download HTTP {r.status_code}")
            return None
        ext = Path(file_path).suffix.lower()
        return r.content, ext if ext in _EXTS else ".jpg"
    except Exception as e:  # noqa: BLE001
        # Never echo the URL: it carries the token.
        print(f"save_media: network error ({type(e).__name__})")
        return None


def _load_failed(media_dir: Path) -> dict:
    try:
        return json.loads((media_dir / "failed.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def run(token: str, logs_dir: Path, media_dir: Path, months: int = 2,
        now: datetime | None = None, session=requests,
        limit: int = MAX_PER_RUN) -> dict:
    now = now or datetime.now(timezone.utc)
    failed = _load_failed(media_dir)
    stats = {"saved": 0, "failed": 0, "skipped": 0}
    for log in recent_logs(logs_dir, months, now):
        folder = media_dir / log.parent.name
        for msg_id, file_id in tagged_images(log):
            if existing(folder, msg_id) or failed.get(file_id, 0) >= MAX_ATTEMPTS:
                stats["skipped"] += 1
                continue
            if stats["saved"] + stats["failed"] >= limit:
                continue
            got = download(token, file_id, session=session)
            if got is None:
                failed[file_id] = failed.get(file_id, 0) + 1
                stats["failed"] += 1
                continue
            data, ext = shrink(*got)
            folder.mkdir(parents=True, exist_ok=True)
            (folder / f"{msg_id}{ext}").write_bytes(data)
            failed.pop(file_id, None)
            stats["saved"] += 1
    if failed or (media_dir / "failed.json").exists():
        media_dir.mkdir(parents=True, exist_ok=True)
        (media_dir / "failed.json").write_text(
            json.dumps(failed, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    return stats


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--months", type=int, default=2)
    args = parser.parse_args(argv)
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "")
    if not token:
        print("save_media: no TELEGRAM_BOT_TOKEN; nothing to do")
        return 0
    try:
        stats = run(token, LOGS_DIR, MEDIA_DIR, months=args.months)
    except Exception as e:  # noqa: BLE001 - never fail the job
        print(f"save_media: gave up ({type(e).__name__})")  # no message: it can hold the token URL
        return 0
    print(f"save_media: {stats}")
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
