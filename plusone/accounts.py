"""People who share one PlusOne app. The owner (the login in your secrets) keeps the original tables; everyone else
is listed here and gets a private set of tables of their own (a Postgres schema, or a separate SQLite file), so
nobody's data can touch anyone else's. Passwords are only ever stored as salted hashes."""

from __future__ import annotations

import functools
import re
from datetime import datetime, timezone

import pandas as pd
from sqlalchemy import Column, Integer, MetaData, String, Table, text
from sqlalchemy.exc import IntegrityError

from plusone import auth, db

MIN_PASSWORD = 10
registry = MetaData()
users = Table(
    "plusone_users", registry,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("username", String(32), nullable=False, unique=True),
    Column("password_hash", String(200), nullable=False),
    Column("created_at", String(32), nullable=False),
)


def _engine():
    """The registry lives with the owner's data. Every call makes sure the table exists."""
    eng = db.engine_for(None)
    registry.create_all(eng)
    if eng.dialect.name == "postgresql":
        with eng.begin() as conn:
            conn.execute(text('ALTER TABLE "plusone_users" ENABLE ROW LEVEL SECURITY'))
    return eng


def clean_username(name: str) -> str:
    name = (name or "").strip().lower()
    if not re.fullmatch(r"[a-z][a-z0-9_]{2,31}", name):
        raise ValueError("Usernames are 3-32 characters: lowercase letters, digits and underscores, starting with a letter.")
    return name


def scope_for(username: str) -> str:
    """The private data area for this person."""
    return f"u_{clean_username(username)}"


def _check_password(password: str) -> None:
    if len(password) < MIN_PASSWORD:
        raise ValueError(f"Use at least {MIN_PASSWORD} characters for the password.")


def create_user(username: str, password: str, owner_username: str = "") -> str:
    name = clean_username(username)
    if name == owner_username.strip().lower():
        raise ValueError("That username belongs to the owner.")
    _check_password(password)
    try:
        with _engine().begin() as conn:
            conn.execute(users.insert().values(
                username=name, password_hash=auth.hash_password(password), created_at=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S"),
            ))
    except IntegrityError:
        raise ValueError(f"'{name}' already has an account.") from None
    return name


def get_user(username: str) -> dict | None:
    try:
        name = clean_username(username)
    except ValueError:
        return None
    with _engine().connect() as conn:
        row = conn.execute(text("SELECT username, password_hash FROM plusone_users WHERE username = :u"), {"u": name}).mappings().first()
    return dict(row) if row else None


def list_users() -> pd.DataFrame:
    with _engine().connect() as conn:
        return pd.read_sql_query(text("SELECT username, created_at FROM plusone_users ORDER BY id"), conn)


def set_password(username: str, password: str) -> None:
    _check_password(password)
    with _engine().begin() as conn:
        done = conn.execute(users.update().where(users.c.username == clean_username(username)).values(password_hash=auth.hash_password(password)))
    if not done.rowcount:
        raise ValueError("No such user.")


def remove_user(username: str) -> None:
    """Removes the login only. Their workout and food data stays where it is, and returns if the same name is added again."""
    with _engine().begin() as conn:
        conn.execute(users.delete().where(users.c.username == clean_username(username)))


@functools.cache
def _dummy_hash() -> str:
    return auth.hash_password("not-a-real-password")


def verify_login(username: str, password: str) -> bool:
    """Check a friend's password. Always hashes once, so timing doesn't reveal whether the username exists."""
    found = get_user(username)
    ok = auth.verify_password(password, found["password_hash"] if found else _dummy_hash())
    return bool(found) and ok
