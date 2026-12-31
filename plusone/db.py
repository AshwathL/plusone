"""Database layer: SQLAlchemy Core on a local SQLite file (any other SQLAlchemy URL via DATABASE_URL)."""

from __future__ import annotations

import json
import os
import re
from pathlib import Path

import pandas as pd
import streamlit as st
from sqlalchemy import (
    Column,
    Float,
    ForeignKey,
    Integer,
    MetaData,
    String,
    Table,
    Text,
    bindparam,
    create_engine,
    event,
    insert,
    text,
)
from sqlalchemy.engine import Engine

from plusone import foods_seed, seed

DEFAULT_SQLITE = Path(__file__).resolve().parent.parent / "data" / "plusone.db"

metadata = MetaData()

exercises = Table(
    "exercises", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("name", String(120), nullable=False, unique=True),
    Column("muscle", String(40), nullable=False),
    Column("equipment", String(40), nullable=False),
    Column("increment_kg", Float, nullable=False, default=2.5),
    Column("is_custom", Integer, nullable=False, default=0),
)
routines = Table(
    "routines", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("name", String(120), nullable=False),
    Column("position", Integer, nullable=False, default=0),
)
routine_exercises = Table(
    "routine_exercises", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("routine_id", Integer, ForeignKey("routines.id", ondelete="CASCADE"), nullable=False),
    Column("exercise_id", Integer, ForeignKey("exercises.id"), nullable=False),
    Column("position", Integer, nullable=False, default=0),
    Column("sets", Integer, nullable=False, default=3),
    Column("rep_min", Integer, nullable=False, default=8),
    Column("rep_max", Integer, nullable=False, default=12),
    Column("rest_sec", Integer, nullable=False, default=90),
)
workouts = Table(
    "workouts", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("routine_id", Integer, nullable=True),
    Column("name", String(120), nullable=False),
    Column("day", String(10), nullable=False),  # local calendar day the workout started
    Column("started_at", String(32), nullable=False),  # UTC ISO
    Column("finished_at", String(32), nullable=True),
    Column("notes", Text, nullable=False, default=""),
)
workout_exercises = Table(
    "workout_exercises", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("workout_id", Integer, ForeignKey("workouts.id", ondelete="CASCADE"), nullable=False),
    Column("exercise_id", Integer, ForeignKey("exercises.id"), nullable=False),
    Column("position", Integer, nullable=False, default=0),
    Column("sets", Integer, nullable=False, default=3),
    Column("rep_min", Integer, nullable=False, default=8),
    Column("rep_max", Integer, nullable=False, default=12),
    Column("rest_sec", Integer, nullable=False, default=90),
)
sets = Table(
    "sets", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("workout_id", Integer, ForeignKey("workouts.id", ondelete="CASCADE"), nullable=False),
    Column("workout_exercise_id", Integer, ForeignKey("workout_exercises.id", ondelete="CASCADE"), nullable=False),
    Column("exercise_id", Integer, ForeignKey("exercises.id"), nullable=False),
    Column("set_no", Integer, nullable=False),
    Column("weight_kg", Float, nullable=False),
    Column("reps", Integer, nullable=False),
    Column("warmup", Integer, nullable=False, default=0),
    Column("created_at", String(32), nullable=False),
)
body_log = Table(
    "body_log", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("day", String(10), nullable=False, unique=True),
    Column("weight_kg", Float, nullable=False),
    Column("bf_pct", Float, nullable=True),
    Column("bf_method", String(20), nullable=True),
    Column("sites", Text, nullable=True),  # JSON of skinfold mm
    Column("calories", Float, nullable=True),
    Column("notes", Text, nullable=False, default=""),
)
settings = Table(
    "settings", metadata,
    Column("key", String(60), primary_key=True),
    Column("value", Text, nullable=False),
)


def _nutrients() -> list[Column]:
    return [Column(n, Float, nullable=False, default=0.0) for n in ("kcal", "protein_g", "carb_g", "fat_g", "fibre_g", "chol_mg")]


# Values on ``foods`` are per 100 g; values on ``food_log`` are totals for the amount eaten (a snapshot, so
# editing a food later doesn't rewrite your history).
foods = Table(
    "foods", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("name", String(120), nullable=False, unique=True),
    Column("category", String(40), nullable=False, default="My foods"),
    *_nutrients(),
    Column("serving_name", String(40), nullable=False, default="serving"),
    Column("serving_g", Float, nullable=False, default=100.0),
    Column("source", String(20), nullable=False, default="custom"),  # estimate | custom | recipe
)
recipe_items = Table(
    "recipe_items", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("recipe_id", Integer, nullable=False),
    Column("name", String(120), nullable=False),
    Column("grams", Float, nullable=False),
)
food_log = Table(
    "food_log", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("day", String(10), nullable=False, index=True),
    Column("meal", String(20), nullable=False),
    Column("name", String(120), nullable=False),
    Column("grams", Float, nullable=False),
    *_nutrients(),
)
tape_log = Table(  # tape-measure readings; NULL = not measured that day
    "tape_log", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("day", String(10), nullable=False, unique=True),
    Column("waist_cm", Float, nullable=True),
    Column("chest_cm", Float, nullable=True),
    Column("arm_cm", Float, nullable=True),
    Column("thigh_cm", Float, nullable=True),
    Column("hips_cm", Float, nullable=True),
)
meal_slots = Table(
    "meal_slots", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("name", String(20), nullable=False, unique=True),
    Column("time", String(5), nullable=False, default=""),
    Column("position", Integer, nullable=False),
)
plan_items = Table(
    "plan_items", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("slot_id", Integer, nullable=False),
    Column("food_name", String(120), nullable=False),
    Column("grams", Float, nullable=False),
)
day_log = Table(
    "day_log", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("day", String(10), nullable=False, unique=True),
    Column("water_ml", Integer, nullable=False, default=0),
    Column("steps", Integer, nullable=False, default=0),
    Column("complete", Integer, nullable=False, default=0),
)


def database_url() -> str:
    """Env var DATABASE_URL, then Streamlit secret ``database_url``, else a local SQLite file.

    Postgres (for example Supabase's session pooler string) works through psycopg2.
    """
    url = os.environ.get("DATABASE_URL")
    if not url:
        try:
            url = st.secrets.get("database_url")
        except Exception:  # no secrets file configured
            url = None
    if not url:
        return f"sqlite:///{DEFAULT_SQLITE}"
    url = url.strip()
    for prefix in ("postgres://", "postgresql://"):  # name the driver we install; SQLAlchemy may default to another
        if url.startswith(prefix):
            url = "postgresql+psycopg2://" + url.removeprefix(prefix)
    return url


def database_schema() -> str | None:
    """Optional Postgres schema (env ``DB_SCHEMA`` or secret ``db_schema``), so several people can share one
    database with completely separate tables. Ignored for SQLite."""
    name = os.environ.get("DB_SCHEMA")
    if not name:
        try:
            name = st.secrets.get("db_schema")
        except Exception:  # no secrets file configured
            name = None
    if not name:
        return None
    name = str(name).strip().lower()
    if not re.fullmatch(r"[a-z][a-z0-9_]{0,40}", name) or name in ("public", "auth", "storage", "extensions", "realtime", "graphql", "vault"):
        raise ValueError("db_schema must be 1-41 lowercase letters, digits or underscores, start with a letter, and not be a Supabase system name.")
    return name


def backend_name() -> str:
    if database_url().startswith("sqlite"):
        return "SQLite (local file)"
    return f"Postgres (schema {database_schema()})" if database_schema() else "Postgres"


def current_scope() -> str | None:
    """Whose data this session sees: None is the owner (the original tables), else a person's own area (``u_name``)."""
    try:
        return st.session_state.get("scope") or None
    except Exception:  # outside a Streamlit run
        return None


def engine() -> Engine:
    """The database engine for whoever is signed in."""
    return engine_for(current_scope())


def engine_for(scope: str | None = None) -> Engine:
    return _engine(database_url(), scope, database_schema())


def use_schema(schema: str):
    """Connect hook that creates the schema if needed and points the connection at it, or fails rather than carry on
    in the wrong place."""
    if not re.fullmatch(r"[a-z][a-z0-9_]{0,40}", schema):
        raise ValueError(f"Not a safe schema name: {schema!r}")

    def hook(dbapi_conn, _record) -> None:
        cur = dbapi_conn.cursor()
        cur.execute(f'CREATE SCHEMA IF NOT EXISTS "{schema}"')
        cur.execute(f'SET search_path TO "{schema}"')
        cur.execute("SELECT current_schema()")
        row = cur.fetchone()
        cur.close()
        dbapi_conn.commit()  # a rolled-back SET would be undone when the pool resets the connection
        if not row or row[0] != schema:
            dbapi_conn.close()
            raise RuntimeError(f"Could not switch the database connection to schema {schema!r}.")

    return hook


def _scoped_sqlite_path(path: str, scope: str | None) -> str:
    if not scope:
        return path
    p = Path(path)
    return str(p.with_name(f"{p.stem}-{scope}{p.suffix}"))


@st.cache_resource(show_spinner=False)
def _engine(url: str, scope: str | None, owner_schema: str | None) -> Engine:
    if url.startswith("sqlite"):
        path = _scoped_sqlite_path(url.removeprefix("sqlite:///"), scope)
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        eng = create_engine(f"sqlite:///{path}", connect_args={"check_same_thread": False})

        @event.listens_for(eng, "connect")
        def _pragmas(dbapi_conn, _):  # pragma: no cover - driver hook
            cur = dbapi_conn.cursor()
            cur.execute("PRAGMA foreign_keys=ON")
            cur.execute("PRAGMA journal_mode=WAL")
            cur.close()
    else:
        eng = create_engine(url, pool_pre_ping=True, pool_size=3, max_overflow=2, pool_recycle=300)
        schema = scope or owner_schema
        if schema:
            # Registered before ANY connection exists: a connection opened earlier would sit in the pool still pointing at
            # the default tables (the owner's) and quietly read and write the wrong person's data.
            event.listen(eng, "connect", use_schema(schema))
    metadata.create_all(eng)
    if eng.dialect.name == "postgresql":
        # Supabase publishes every table in the public schema through its web API. Row-level security with no policies
        # shuts that door; this app connects as the database owner, which is not affected by it.
        with eng.begin() as conn:
            for table in metadata.sorted_tables:
                conn.execute(text(f'ALTER TABLE "{table.name}" ENABLE ROW LEVEL SECURITY'))
    sync_seed_exercises(eng)
    sync_seed_foods(eng)
    return eng


def retired(conn, key: str) -> set[str]:
    """Lower-cased names of built-ins you renamed or deleted (stored in settings under ``key``)."""
    raw = conn.execute(text("SELECT value FROM settings WHERE key = :k"), {"k": key}).scalar()
    return set(json.loads(raw)) if raw else set()


def set_retired(key: str, name: str, is_retired: bool = True) -> None:
    with engine().begin() as conn:
        names = retired(conn, key)
        names = names | {name.lower()} if is_retired else names - {name.lower()}
        conn.execute(text("DELETE FROM settings WHERE key = :k"), {"k": key})
        conn.execute(insert(settings).values(key=key, value=json.dumps(sorted(names))))


def sync_seed_exercises(eng: Engine | None = None) -> int:
    """Make sure every built-in exercise exists (and apply library renames). Safe to run repeatedly.

    Your own exercises are never changed; a built-in whose name you already created yourself is skipped.
    Returns how many exercises were added.
    """
    eng = eng or engine()
    with eng.begin() as conn:
        existing = {str(r[0]).lower() for r in conn.execute(text("SELECT name FROM exercises"))}
        for old, new in seed.RENAMES.items():
            if old.lower() in existing and new.lower() not in existing:
                conn.execute(text("UPDATE exercises SET name = :new WHERE name = :old AND is_custom = 0"), {"new": new, "old": old})
                existing = (existing - {old.lower()}) | {new.lower()}
        skip = existing | retired(conn, "retired_exercises")
        missing = [
            {"name": n, "muscle": m, "equipment": e, "increment_kg": inc, "is_custom": 0}
            for n, m, e, inc in seed.EXERCISES
            if n.lower() not in skip
        ]
        if missing:
            conn.execute(insert(exercises), missing)
    return len(missing)


def sync_seed_foods(eng: Engine | None = None) -> int:
    """Add any starter foods that are missing. Foods you added or edited are left alone."""
    eng = eng or engine()
    keys = ("name", "category", "kcal", "protein_g", "carb_g", "fat_g", "fibre_g", "chol_mg", "serving_name", "serving_g")
    with eng.begin() as conn:
        existing = {str(r[0]).lower() for r in conn.execute(text("SELECT name FROM foods"))}
        skip = existing | retired(conn, "retired_foods")
        missing = [dict(zip(keys, row, strict=True), source="estimate") for row in foods_seed.FOODS if row[0].lower() not in skip]
        if missing:
            conn.execute(insert(foods), missing)
        if not conn.execute(text("SELECT COUNT(*) FROM meal_slots")).scalar():
            conn.execute(insert(meal_slots), [
                {"name": n, "time": t, "position": i}
                for i, (n, t) in enumerate([("Breakfast", "08:00"), ("Lunch", "12:30"), ("Snack", "16:30"), ("Dinner", "20:00")])
            ])
    return len(missing)


def _stmt(sql: str, params: dict):
    stmt = text(sql)
    lists = [bindparam(k, expanding=True) for k, v in params.items() if isinstance(v, (list, tuple))]
    return stmt.bindparams(*lists) if lists else stmt


def query(sql: str, **params) -> pd.DataFrame:
    with engine().connect() as conn:
        return pd.read_sql_query(_stmt(sql, params), conn, params=params or None)


def query_scoped(scope: str | None, sql: str, **params) -> pd.DataFrame:
    """Read from one person's tables explicitly (used by tests and admin tools, never by pages)."""
    with engine_for(scope).connect() as conn:
        return pd.read_sql_query(_stmt(sql, params), conn, params=params or None)


def execute(sql: str, **params) -> None:
    with engine().begin() as conn:
        conn.execute(_stmt(sql, params), params)


def insert_row(table: Table, **values) -> int:
    with engine().begin() as conn:
        result = conn.execute(insert(table).values(**values))
        pk = result.inserted_primary_key
        assert pk is not None
        return int(pk[0])
