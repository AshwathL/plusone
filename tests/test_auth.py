import pytest
from streamlit.testing.v1 import AppTest

from plusone import auth

APP = __import__("pathlib").Path(__file__).resolve().parent.parent / "streamlit_app.py"
FAST_HASH = auth.hash_password("correct horse battery", iterations=1000)


def test_password_hash_roundtrip():
    assert auth.verify_password("correct horse battery", FAST_HASH)
    assert not auth.verify_password("wrong", FAST_HASH)
    assert not auth.verify_password("x", "garbage")
    assert auth.hash_password("a" * 12) != auth.hash_password("a" * 12)  # salted


def test_token_lifetime_is_six_hours():
    key = auth.signing_key(FAST_HASH, "s3cret")
    token = auth.make_token("me", key, now=1_000_000)
    assert auth.verify_token(token, "me", key, now=1_000_000 + 6 * 3600 - 5) == 1_000_000 + 6 * 3600
    assert auth.verify_token(token, "me", key, now=1_000_000 + 6 * 3600 + 5) is None  # expired


def test_token_rejects_tampering_and_other_users():
    key = auth.signing_key(FAST_HASH, "s3cret")
    token = auth.make_token("me", key, now=1_000_000)
    exp, sig = token.split(".")
    assert auth.verify_token(f"{int(exp) + 99999}.{sig}", "me", key, now=1_000_000) is None  # extended expiry
    assert auth.verify_token(token, "someone-else", key, now=1_000_000) is None
    assert auth.verify_token(token, "me", auth.signing_key("other-hash", "s3cret"), now=1_000_000) is None
    assert auth.verify_token(None, "me", key) is None and auth.verify_token("abc", "me", key) is None


def test_limiter_locks_then_expires():
    lim = auth.LoginLimiter(max_attempts=3, window=60)
    for t in (0, 1, 2):
        assert lim.locked_for(now=t) == 0
        lim.record_failure(now=t)
    assert lim.locked_for(now=3) > 0
    assert lim.locked_for(now=70) == 0


@pytest.fixture()
def login_env(tmp_db, monkeypatch):
    monkeypatch.setenv("PLUSONE_USERNAME", "ash")
    monkeypatch.setenv("PLUSONE_PASSWORD_HASH", FAST_HASH)
    monkeypatch.setenv("PLUSONE_AUTH_SECRET", "unit-test-secret")
    import streamlit as st

    st.cache_resource.clear()


def test_app_is_locked_until_login(login_env):
    at = AppTest.from_file(str(APP), default_timeout=30).run()
    assert at.text_input[0].label == "Username"
    assert not [b for b in at.button if b.label == "Start workout"]  # app body not rendered

    at.text_input[0].set_value("ash")
    at.text_input[1].set_value("wrong password")
    at.get("form_submit_button")[0].click().run()
    assert at.error and "Wrong username or password" in at.error[0].value

    at.text_input[0].set_value("ash")
    at.text_input[1].set_value("correct horse battery")
    at.get("form_submit_button")[0].click().run()
    assert not at.exception and not at.text_input  # login form gone; app is showing
    assert at.session_state["auth_exp"] > 0


def test_lockout_after_repeated_failures(login_env):
    at = AppTest.from_file(str(APP), default_timeout=30).run()
    for _ in range(5):
        at.text_input[0].set_value("ash")
        at.text_input[1].set_value("nope")
        at.get("form_submit_button")[0].click().run()
    at.text_input[0].set_value("ash")
    at.text_input[1].set_value("correct horse battery")
    at.get("form_submit_button")[0].click().run()
    assert at.error and "Too many attempts" in at.error[0].value
    assert "auth_exp" not in at.session_state or not at.session_state["auth_exp"]


def test_backup_restore_roundtrip(tmp_db):
    from datetime import date

    from plusone import store

    ids = store.apply_template("Full body (3 days)")
    wid = store.start_workout(ids[0], date(2025, 1, 6))
    we = store.workout_exercises(wid).iloc[0]
    store.log_set(wid, int(we["id"]), int(we["exercise_id"]), 100.0, 5, False)
    store.finish_workout(wid, "note")
    store.save_body_entry(date(2025, 1, 6), 85.5, 18.0, "manual", None, 2500.0)
    store.set_settings(units="lb", goal_bf=14.0)
    backup = store.export_tables()

    with pytest.raises(ValueError, match="complete"):
        store.import_tables({"exercises": backup["exercises"]})  # partial backups are refused...
    assert len(store.sets_frame()) == 1  # ...and nothing was touched

    store.discard_workout(wid)  # simulate a wiped app, then restore
    store.save_body_entry(date(2025, 2, 2), 70.0)
    counts = store.import_tables(backup)
    assert counts["sets"] == 1 and counts["body_log"] == 1
    assert len(store.sets_frame()) == 1
    assert store.body_frame()["bf_pct"].iloc[0] == 18.0
    assert store.get_settings()["units"] == "lb"
    assert store.workout_detail(wid)["reps"].iloc[0] == 5

    assert len(store.body_frame()) == 1  # the stray entry was replaced by the backup's contents


def test_login_page_says_why_a_saved_sign_in_was_not_used(login_env):
    at = AppTest.from_file(str(APP), default_timeout=30).run()
    assert any("Why you're seeing this" in c.value and "No saved sign-in reached" in c.value for c in at.caption)
