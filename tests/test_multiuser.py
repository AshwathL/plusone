"""Several people on one app: separate logins, separate data."""

import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest

from plusone import accounts, auth, db, store

APP = __import__("pathlib").Path(__file__).resolve().parent.parent / "streamlit_app.py"
OWNER_HASH = auth.hash_password("owner password here", iterations=1000)


@pytest.fixture()
def shared(tmp_db, monkeypatch):
    monkeypatch.setenv("PLUSONE_USERNAME", "ash")
    monkeypatch.setenv("PLUSONE_PASSWORD_HASH", OWNER_HASH)
    monkeypatch.setenv("PLUSONE_AUTH_SECRET", "unit-test-secret")
    st.cache_resource.clear()


def test_usernames_are_validated():
    assert accounts.clean_username("  Friend_1 ") == "friend_1"
    for bad in ("", "ab", "1friend", "has space", "x;drop", "a" * 33, "über"):
        with pytest.raises(ValueError, match="Usernames"):
            accounts.clean_username(bad)


def test_create_verify_reset_remove(tmp_db):
    accounts.create_user("Friend", "temporary pass 1", owner_username="ash")
    assert accounts.verify_login("friend", "temporary pass 1")
    assert accounts.verify_login("FRIEND", "temporary pass 1")
    assert not accounts.verify_login("friend", "wrong")
    assert not accounts.verify_login("nobody", "temporary pass 1")
    with pytest.raises(ValueError, match="already"):
        accounts.create_user("friend", "another password 2")
    with pytest.raises(ValueError, match="owner"):
        accounts.create_user("Ash", "another password 2", owner_username="ash")
    with pytest.raises(ValueError, match="at least"):
        accounts.create_user("shorty", "short")
    accounts.set_password("friend", "brand new password")
    assert not accounts.verify_login("friend", "temporary pass 1") and accounts.verify_login("friend", "brand new password")
    assert accounts.list_users()["username"].tolist() == ["friend"]
    assert "password" not in " ".join(accounts.list_users().columns).lower()  # hashes never leave the module via the list
    accounts.remove_user("friend")
    assert not accounts.verify_login("friend", "brand new password") and accounts.list_users().empty


def test_passwords_are_stored_as_hashes(tmp_db):
    accounts.create_user("friend", "temporary pass 1")
    stored = accounts.get_user("friend")["password_hash"]
    assert stored.startswith("pbkdf2_sha256$") and "temporary" not in stored


def test_each_person_has_their_own_tables(tmp_db):
    mine = db.engine_for(None)
    theirs = db.engine_for(accounts.scope_for("friend"))
    assert mine is not theirs
    st.session_state["scope"] = accounts.scope_for("friend")
    try:
        store.add_exercise("Friend only lift", "Back", "Machine", 5)
        assert "Friend only lift" in store.list_exercises()["name"].tolist()
    finally:
        st.session_state["scope"] = None
    assert "Friend only lift" not in store.list_exercises()["name"].tolist()  # the owner's library is untouched
    store.add_exercise("Owner only lift", "Back", "Machine", 5)
    st.session_state["scope"] = accounts.scope_for("friend")
    try:
        assert "Owner only lift" not in store.list_exercises()["name"].tolist()
    finally:
        st.session_state["scope"] = None


def test_cookie_roundtrip_hides_nothing_unsafe():
    value = auth.encode_cookie("ash", "1700000000.abcdef")
    assert auth.decode_cookie(value) == ("ash", "1700000000.abcdef")
    assert all(c.isalnum() or c in ".-_" for c in auth.encode_cookie("wéird name", "1.a"))
    assert auth.decode_cookie(auth.encode_cookie("wéird name", "1.a"))[0] == "wéird name"
    for junk in (None, "", "abc", "zz.1.a", "a.b", "a.b.c.d"):
        assert auth.decode_cookie(junk) is None


def sign_in(at, name, password):
    at.text_input[0].set_value(name)
    at.text_input[1].set_value(password)
    at.get("form_submit_button")[0].click().run()


def test_friend_signs_in_and_sees_only_their_own_data(shared):
    accounts.create_user("friend", "temporary pass 1", owner_username="ash")
    store.add_exercise("Owner only lift", "Back", "Machine", 5)

    at = AppTest.from_file(str(APP), default_timeout=30).run()
    sign_in(at, "friend", "temporary pass 1")
    assert not at.exception, [e.value for e in at.exception]
    assert at.session_state["user"] == "friend" and at.session_state["is_owner"] is False
    assert at.session_state["scope"] == "u_friend"
    friend_lib = db.query_scoped("u_friend", "SELECT name FROM exercises")["name"].tolist()
    assert "Owner only lift" not in friend_lib and "Barbell Row" in friend_lib  # their own tables, seeded separately

    at.switch_page("app_pages/settings.py").run()
    assert not at.exception, [e.value for e in at.exception]
    assert not [e for e in at.expander if "People who can use" in e.label]  # only the owner manages people
    assert [e for e in at.expander if e.label == "Change my password"]


def test_owner_adds_a_person_and_keeps_original_tables(shared):
    at = AppTest.from_file(str(APP), default_timeout=30).run()
    sign_in(at, "ash", "owner password here")
    assert at.session_state["is_owner"] is True and not at.session_state["scope"]
    at.switch_page("app_pages/settings.py").run()
    assert [e for e in at.expander if "People who can use" in e.label]
    at.text_input(key="user_new_name").set_value("friend")
    at.text_input(key="user_new_pass").set_value("temporary pass 1")
    next(b for b in at.get("form_submit_button") if b.label == "Add person").click().run()
    assert not at.exception, [e.value for e in at.exception]
    assert accounts.verify_login("friend", "temporary pass 1")
    assert any("Added friend" in s.value for s in at.success)


def test_wrong_and_unknown_logins_get_the_same_message(shared):
    accounts.create_user("friend", "temporary pass 1")
    for name, pw in (("friend", "bad password"), ("ghost", "temporary pass 1"), ("ash", "bad password")):
        at = AppTest.from_file(str(APP), default_timeout=30).run()
        sign_in(at, name, pw)
        assert at.error and "Wrong username or password" in at.error[0].value


def test_one_persons_typos_dont_lock_another_out(shared):
    accounts.create_user("friend", "temporary pass 1")
    at = AppTest.from_file(str(APP), default_timeout=30).run()
    for _ in range(5):
        sign_in(at, "friend", "nope")
    sign_in(at, "friend", "temporary pass 1")
    assert at.error and "Too many attempts" in at.error[0].value
    other = AppTest.from_file(str(APP), default_timeout=30).run()
    sign_in(other, "ash", "owner password here")
    assert not other.exception and other.session_state["is_owner"] is True


def test_signing_out_clears_the_session(shared):
    at = AppTest.from_file(str(APP), default_timeout=30).run()
    sign_in(at, "ash", "owner password here")
    at.switch_page("app_pages/settings.py").run()
    at.session_state["leftover"] = "owner's data"
    next(b for b in at.button if b.label == "Sign out").click().run()
    assert "leftover" not in at.session_state and at.text_input[0].label == "Username"
