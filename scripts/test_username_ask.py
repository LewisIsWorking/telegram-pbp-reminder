"""👋 A joiner with no Telegram username is asked to set one in Main Chat, once (Lewis, 2026-11-29)."""
from datetime import datetime, timedelta, timezone

from players.group_members import on_group_post
from players.username_ask import STATE_KEY, joined_users, maybe_remind, on_join

NOW = datetime(2026, 11, 29, 6, tzinfo=timezone.utc)
CONFIG = {"group_id": -100, "topic_pairs": [{"code": "C01", "group_id": -200}]}
WYLLAM = {"id": 7, "first_name": "Wyllam"}


def _cm(user, old="left", new="member", chat=-100, **new_extra):
    return {"chat_member": {"chat": {"id": chat}, "old_chat_member": {"status": old, "user": user},
                            "new_chat_member": {"status": new, "user": user, **new_extra}}}


def _service(users, chat=-100):
    return {"message": {"chat": {"id": chat}, "new_chat_members": users}}


def _join(update, state, ok=True, now=NOW, linked=frozenset({"7"})):
    sent = []
    n = on_join(update, CONFIG, state, now=now, send=lambda g, t, text, mode: sent.append((g, t, text, mode)) or ok,
                linked=lambda: linked)
    return n, sent


def test_an_unlinked_joiner_with_no_username_gets_ONE_welcome_with_both_asks():
    state = {}
    n, sent = _join(_cm(WYLLAM), state, linked=frozenset())
    assert n == 1 and len(sent) == 1
    text = sent[0][2]
    assert "Settings -> Account -> Username" in text and "isn't linked to ComeOnOver" in text
    assert state["coo_link_nudges"]["7"] == NOW.isoformat()  # so coo_link's first-post nudge stays quiet
    assert _join(_service([WYLLAM]), state, linked=frozenset()) == (0, [])


def test_an_unlinked_joiner_with_a_username_gets_the_link_steps_only():
    n, sent = _join(_cm({**WYLLAM, "username": "wyl"}), {}, linked=frozenset())
    assert n == 1 and "Username" not in sent[0][2] and "isn't linked" in sent[0][2]


def test_unknown_linked_ids_mean_no_link_steps():
    n, sent = _join(_cm({**WYLLAM, "username": "wyl"}), {}, linked=None)
    assert (n, sent) == (0, [])


def test_a_joiner_without_a_username_is_asked_in_main_chat_by_mention():
    state = {}
    n, sent = _join(_cm(WYLLAM), state)
    assert n == 1
    group, thread, text, mode = sent[0]
    assert (group, thread, mode) == (-100, None, "HTML")  # General topic = no thread id
    assert '<a href="tg://user?id=7">Wyllam</a>' in text
    assert "Settings -> Account -> Username" in text
    assert state[STATE_KEY]["7"]["asked"] == NOW.isoformat()


def test_a_joiner_with_a_username_is_not_asked():
    assert _join(_cm({**WYLLAM, "username": "wyl"}), {}) == (0, [])


def test_the_same_join_arriving_twice_asks_once_and_a_rejoin_is_not_asked():
    state = {}
    assert _join(_cm(WYLLAM), state)[0] == 1
    assert _join(_service([WYLLAM]), state) == (0, [])
    assert _join(_cm(WYLLAM), state, now=NOW + timedelta(days=40)) == (0, [])


def test_a_failed_send_is_not_recorded_so_the_next_join_update_tries_again():
    state = {}
    assert _join(_cm(WYLLAM), state, ok=False)[0] == 0
    assert STATE_KEY not in state or "7" not in state[STATE_KEY]


def test_what_counts_as_a_join():
    assert joined_users(_cm(WYLLAM, old="member", new="left"), CONFIG) == []          # a leave
    assert joined_users(_cm(WYLLAM, old="member", new="administrator"), CONFIG) == []  # a promotion
    assert joined_users(_cm(WYLLAM, old="kicked", new="restricted", is_member=True), CONFIG) == [WYLLAM]
    assert joined_users(_cm(WYLLAM, new="restricted", is_member=False), CONFIG) == []
    assert joined_users(_cm(WYLLAM, chat=-200), CONFIG) == [WYLLAM]                  # a campaign's own group
    assert joined_users(_cm(WYLLAM, chat=-5), CONFIG) == []                         # not ours
    assert joined_users(_service([WYLLAM, {"id": 9, "is_bot": True}]), CONFIG) == [WYLLAM]
    assert joined_users(_service([WYLLAM], chat=-5), CONFIG) == []


def _post(user, thread=1):
    return {"chat": {"id": -100}, "message_thread_id": thread, "from": user, "text": "hi", "date": None}


def _remind(state, user, when, ok=True):
    sent = []
    r = maybe_remind(_post(user), CONFIG, state, now=when, send=lambda g, t, text, mode: sent.append(text) or ok)
    return r, sent


def test_one_reminder_a_day_later_if_they_still_have_no_username():
    state = {STATE_KEY: {"7": {"asked": NOW.isoformat()}}}
    assert _remind(state, WYLLAM, NOW + timedelta(hours=12)) == (False, [])  # too soon
    assert _remind(state, WYLLAM, NOW + timedelta(days=2), ok=False)[0] is False  # send failed, not recorded
    r, sent = _remind(state, WYLLAM, NOW + timedelta(days=2))
    assert r and "Settings -> Account -> Username" in sent[0]
    assert _remind(state, WYLLAM, NOW + timedelta(days=9)) == (False, [])  # never twice


def test_no_reminder_once_they_set_one_or_if_they_were_never_asked():
    state = {STATE_KEY: {"7": {"asked": NOW.isoformat()}}}
    assert _remind(state, {**WYLLAM, "username": "wyl"}, NOW + timedelta(days=2)) == (False, [])
    assert _remind({}, WYLLAM, NOW + timedelta(days=2)) == (False, [])


def test_a_group_post_from_someone_never_asked_sends_no_reminder():
    state = {}
    on_group_post(_post({"id": 8, "first_name": "Ana", "username": "ana"}), CONFIG, state, None,
                  linked=lambda: {"8"})
    assert STATE_KEY not in state


def test_the_join_service_message_does_not_also_reach_the_group_post_nudge(monkeypatch):
    """The second welcome came from here: the service message looked like a post outside every campaign."""
    import players.group_members as gm
    import players.username_ask as ua
    from dispatch.router import process_updates
    calls = []
    monkeypatch.setattr(ua, "on_join", lambda u, c, s: calls.append("join"))
    monkeypatch.setattr(gm, "on_group_post", lambda *a, **k: calls.append("post"))
    msg = {"message_id": 5, "date": 1, "chat": {"id": -100}, "from": WYLLAM, "new_chat_members": [WYLLAM]}
    process_updates([{"update_id": 1, "message": msg}], {**CONFIG, "topic_pairs": []}, {})
    assert calls == ["join"]


class _Maps:
    to_chat = {"76799": 75826}


def _campaign_post(**over):
    return {"pid": "76799", "user_id": "9", "user_name": "Joseph", "username": "", "text": "hello", **over}


def _ping(parsed):
    from players.username_ask import ping_campaign_post
    sent = []
    ok = ping_campaign_post(parsed, CONFIG, _Maps(), send=lambda g, t, text, mode: sent.append((g, t, text)) or True)
    return ok, sent


def test_every_campaign_post_with_no_username_pings_in_the_campaign_chat_topic():
    for _ in range(3):  # every time, not once (Lewis, 2026-11-30)
        ok, sent = _ping(_campaign_post())
        assert ok and sent[0][:2] == (-100, 75826)
        assert 'tg://user?id=9' in sent[0][2] and "Settings -> Account -> Username" in sent[0][2]


def test_no_ping_with_a_username_a_command_or_no_chat_topic():
    assert _ping(_campaign_post(username="joe")) == (False, [])
    assert _ping(_campaign_post(text="/roll d20")) == (False, [])
    assert _ping(_campaign_post(pid="1")) == (False, [])
