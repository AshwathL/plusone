"""End-to-end checks against a REAL Postgres. Skipped unless PLUSONE_TEST_PG_URL points at a throwaway server.

    PLUSONE_TEST_PG_URL=postgresql://... uv run pytest tests/test_postgres_live.py

Every test wipes that database first, so never point it at data you care about.
"""

import io
import os
import threading
import zipfile
from datetime import date
from pathlib import Path

import pandas as pd
import psycopg2
import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest

from plusone import accounts, auth, db, sheet_import, store
from tests.test_sheet_import import workbook

PG = os.environ.get("PLUSONE_TEST_PG_URL")
pytestmark = pytest.mark.skipif(not PG, reason="needs PLUSONE_TEST_PG_URL (a throwaway Postgres)")
APP = str(Path(__file__).resolve().parent.parent / "streamlit_app.py")
OWNER_HASH = auth.hash_password("owner password here", iterations=1000)
PAGES = ["train", "routines", "progress", "food", "body", "plan", "settings", "evidence"]


@pytest.fixture()
def pg(monkeypatch):
    conn = psycopg2.connect(PG)
    conn.autocommit = True
    cur = conn.cursor()
    cur.execute("SELECT nspname FROM pg_namespace WHERE nspname LIKE 'u\\_%'")
    for (name,) in cur.fetchall():
        cur.execute(f'DROP SCHEMA "{name}" CASCADE')
    cur.execute("DROP SCHEMA public CASCADE; CREATE SCHEMA public;")
    conn.close()
    monkeypatch.setenv("DATABASE_URL", PG)
    monkeypatch.setenv("PLUSONE_USERNAME", "ash")
    monkeypatch.setenv("PLUSONE_PASSWORD_HASH", OWNER_HASH)
    monkeypatch.setenv("PLUSONE_AUTH_SECRET", "unit-test-secret")
    st.cache_resource.clear()
    yield
    st.cache_resource.clear()


def sql(query, params=()):
    conn = psycopg2.connect(PG)
    try:
        cur = conn.cursor()
        cur.execute(query, params or None)
        return cur.fetchall() if cur.description else None
    finally:
        conn.commit()
        conn.close()


def sign_in(name, password):
    at = AppTest.from_file(APP, default_timeout=60).run()
    assert not at.exception, [e.value for e in at.exception]
    at.text_input[0].set_value(name)
    at.text_input[1].set_value(password)
    at.get("form_submit_button")[0].click().run()
    assert not at.exception, [e.value for e in at.exception]
    return at


def walk(at):
    for page in PAGES:
        at.switch_page(f"app_pages/{page}.py").run()
        assert not at.exception, (page, [e.value for e in at.exception])


def as_person(scope):
    st.session_state["scope"] = scope


def test_owner_first_start_creates_tables_and_every_page_loads(pg):
    at = sign_in("ash", "owner password here")
    walk(at)
    assert sql("SELECT COUNT(*) FROM public.exercises")[0][0] > 100
    rls = sql("SELECT relrowsecurity FROM pg_class WHERE relname = 'exercises' AND relnamespace = 'public'::regnamespace")
    assert rls == [(True,)]


def test_a_new_person_gets_a_fresh_start_and_never_sees_the_owners_data(pg):
    owner = sign_in("ash", "owner password here")
    store.add_exercise("Owner only lift", "Back", "Machine", 5)
    rid = store.create_routine("Owner secret routine")
    walk(owner)

    owner.switch_page("app_pages/settings.py").run()
    owner.text_input(key="user_new_name").set_value("testuser")
    owner.text_input(key="user_new_pass").set_value("testuser@123")
    next(b for b in owner.get("form_submit_button") if b.label == "Add person").click().run()
    assert not owner.exception, [e.value for e in owner.exception]

    friend = sign_in("testuser", "testuser@123")
    assert friend.session_state["scope"] == "u_testuser" and friend.session_state["is_owner"] is False
    walk(friend)  # no UndefinedTable, no crash on any page
    schemas = {r[0] for r in sql("SELECT nspname FROM pg_namespace WHERE nspname LIKE 'u\\_%'")}
    assert schemas == {"u_testuser"}
    assert sql("SELECT COUNT(*) FROM u_testuser.routines")[0][0] == 0 and sql("SELECT COUNT(*) FROM u_testuser.workouts")[0][0] == 0
    assert sql("SELECT COUNT(*) FROM u_testuser.exercises WHERE name = 'Owner only lift'")[0][0] == 0
    assert sql("SELECT COUNT(*) FROM public.routines WHERE name = 'Owner secret routine'")[0][0] == 1
    assert rid
    # the friend's own tables are protected like the owner's
    assert sql("SELECT relrowsecurity FROM pg_class WHERE relname = 'sets' AND relnamespace = 'u_testuser'::regnamespace") == [(True,)]


def test_what_a_person_saves_lands_in_their_own_schema_only(pg):
    accounts.create_user("testuser", "testuser@123", owner_username="ash")
    friend = sign_in("testuser", "testuser@123")
    as_person("u_testuser")
    ids = store.apply_template("Full body (3 days)")
    wid = store.start_workout(ids[0], date.today())
    we = store.workout_exercises(wid).iloc[0]
    store.log_set(wid, int(we["id"]), int(we["exercise_id"]), 60.0, 8, False)
    store.save_body_entry(date.today(), 70.5, 18.0, "manual")
    store.set_settings(units="lb", body_units="kg")
    as_person(None)
    assert sql("SELECT COUNT(*) FROM u_testuser.sets")[0][0] == 1 and sql("SELECT COUNT(*) FROM u_testuser.body_log")[0][0] == 1
    assert sql("SELECT COUNT(*) FROM public.sets")[0][0] == 0 and sql("SELECT COUNT(*) FROM public.body_log")[0][0] == 0
    assert store.get_settings()["units"] == "kg"  # the owner's settings are untouched
    walk(friend)


def test_every_pooled_connection_stays_in_the_right_schema(pg):
    accounts.create_user("testuser", "testuser@123")
    db.engine_for(None)
    eng = db.engine_for("u_testuser")
    seen, errors = [], []

    def work():
        try:
            for _ in range(15):
                with eng.connect() as conn:
                    seen.append(conn.exec_driver_sql("SELECT current_schema()").scalar())
                    conn.exec_driver_sql("SELECT COUNT(*) FROM settings")  # would fail if it were in a schema without the tables
        except Exception as e:  # noqa: BLE001
            errors.append(repr(e))

    threads = [threading.Thread(target=work) for _ in range(6)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert not errors, errors[:2]
    assert set(seen) == {"u_testuser"}


def test_backup_and_restore_work_on_postgres_and_ids_keep_counting(pg):
    accounts.create_user("testuser", "testuser@123")
    as_person("u_testuser")
    try:
        ids = store.apply_template("Full body (3 days)")
        wid = store.start_workout(ids[0], date(2026, 12, 1))
        we = store.workout_exercises(wid).iloc[0]
        store.log_set(wid, int(we["id"]), int(we["exercise_id"]), 100.0, 5, False)
        store.finish_workout(wid, "note")
        backup = store.export_tables()
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w") as zf:
            for name, frame in backup.items():
                zf.writestr(f"{name}.csv", frame.to_csv(index=False))
        with zipfile.ZipFile(buffer) as zf:
            reloaded = {n[:-4]: pd.read_csv(zf.open(n)) for n in zf.namelist()}
        store.import_tables(reloaded)
        assert len(store.sets_frame()) == 1
        again = store.start_workout(ids[0], date(2026, 12, 2))  # a new row after restoring explicit ids must not collide
        assert again > wid
    finally:
        as_person(None)


def test_sheet_import_and_replace_work_on_postgres(pg):
    accounts.create_user("testuser", "testuser@123")
    as_person("u_testuser")
    try:
        sheets = workbook()
        lifts, body = sheet_import.parse_lifts(sheets, *store.import_context()), sheet_import.parse_body(sheets)
        first = store.import_history(lifts, body, "lb", "kg")
        assert first["workouts"] == 5 and first["weigh_ins"] == 1
        again = store.import_history(lifts, body, "lb", "kg", replace_earlier=True)
        assert again["replaced"] == 5 and again["workouts"] == 5
    finally:
        as_person(None)


def test_long_text_is_refused_politely_not_with_a_database_error(pg):
    from plusone import food

    with pytest.raises(ValueError, match="too long"):
        food.add_food("x" * 121, {"kcal": 100})
