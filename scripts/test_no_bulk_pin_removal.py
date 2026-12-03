"""Regression test: no code may call a Telegram method that removes pins in bulk.

Pins vanished from topics twice (2026-06-15 and 2026-12-01). The first
was ``unpinAllChatMessages``, which clears every pin in the whole group.
The single-message paths (``unpinChatMessage`` and ``deleteMessage``)
are guarded in ``posting.safe_delete`` and have their own bypass tests.

These methods can remove other people's pins or the messages that hold
them, and have no guard at all, so they must never appear in a code
string anywhere in ``scripts/`` or ``tools/``. Comments are allowed, so
the code can still explain why the method is banned.
"""

import io
import tokenize
from pathlib import Path

BANNED = (
    "unpinAllChatMessages",
    "unpinAllForumTopicMessages",
    "unpinAllGeneralForumTopicMessages",
    "deleteMessages",
    "deleteForumTopic",
    "closeForumTopic",
    "closeGeneralForumTopic",
    "deleteChatHistory",
)


def _code_strings(path: Path):
    """Yield (line, text) for every string literal in a Python file.

    Docstrings are skipped: a string that is a whole statement is prose,
    not an argument to anything.
    """
    src = path.read_text(encoding="utf-8")
    prev = None
    for tok in tokenize.generate_tokens(io.StringIO(src).readline):
        if tok.type == tokenize.STRING:
            if prev not in (tokenize.INDENT, tokenize.NEWLINE,
                            tokenize.DEDENT, None, tokenize.NL):
                yield tok.start[0], tok.string
        if tok.type not in (tokenize.COMMENT,):
            prev = tok.type


def test_no_bulk_pin_removal_method_is_called():
    root = Path(__file__).resolve().parent.parent
    hits = []
    for sub in ("scripts", "tools"):
        base = root / sub
        if not base.exists():
            continue
        for fp in base.rglob("*.py"):
            if fp.name == Path(__file__).name or "__pycache__" in fp.parts:
                continue
            for line, text in _code_strings(fp):
                for name in BANNED:
                    if name in text:
                        hits.append(f"{fp.relative_to(root)}:{line} {name}")
    assert not hits, "bulk pin-removing Telegram method in code:\n" + "\n".join(hits)


def test_the_scan_sees_a_call(tmp_path):
    """Sabotage check: the scanner must flag a real call."""
    fp = tmp_path / "bad.py"
    fp.write_text('_post("unpinAllChatMessages", {"chat_id": 1})\n',
                  encoding="utf-8")
    assert any("unpinAllChatMessages" in t for _, t in _code_strings(fp))
