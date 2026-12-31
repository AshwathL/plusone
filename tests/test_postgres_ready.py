"""Checks that don't need a Postgres server: the schema and statements must at least compile for Postgres."""

import pytest
from sqlalchemy.dialects import postgresql
from sqlalchemy.schema import CreateTable

from plusone import db, food


def test_every_table_compiles_for_postgres():
    for table in db.metadata.sorted_tables:
        ddl = str(CreateTable(table).compile(dialect=postgresql.dialect()))
        assert table.name in ddl


@pytest.mark.parametrize("given, expected", [
    ("postgres://u:p@h:5432/postgres", "postgresql+psycopg2://u:p@h:5432/postgres"),
    ("  postgresql://u:p@h/db ", "postgresql+psycopg2://u:p@h/db"),
    ("postgresql+psycopg2://u:p@h/db", "postgresql+psycopg2://u:p@h/db"),
])
def test_database_url_is_normalised(monkeypatch, given, expected):
    monkeypatch.setenv("DATABASE_URL", given)
    assert db.database_url() == expected
    assert db.backend_name() == "Postgres"


def test_long_names_get_a_message_not_a_database_error(tmp_db):
    with pytest.raises(ValueError, match="too long"):
        food.add_food("x" * 121, {"kcal": 100})


def test_the_postgres_url_resolves_to_an_installed_driver(monkeypatch):
    from sqlalchemy import make_url

    monkeypatch.setenv("DATABASE_URL", "postgresql://postgres.abc:pw@aws-0-x.pooler.supabase.com:5432/postgres")
    dialect = make_url(db.database_url()).get_dialect()
    assert dialect.import_dbapi().__name__ == "psycopg2"  # would raise ModuleNotFoundError for psycopg v3


@pytest.mark.parametrize("given, expected", [(None, None), ("  Friend_2 ", "friend_2")])
def test_schema_setting_is_normalised(monkeypatch, given, expected):
    monkeypatch.delenv("DB_SCHEMA", raising=False)
    if given:
        monkeypatch.setenv("DB_SCHEMA", given)
    assert db.database_schema() == expected


@pytest.mark.parametrize("bad", ["public", "auth", "2fast", "x; DROP TABLE sets", "has space", 'quo"te', "a" * 42])
def test_unsafe_schema_names_are_refused(monkeypatch, bad):
    monkeypatch.setenv("DB_SCHEMA", bad)
    with pytest.raises(ValueError, match="db_schema"):
        db.database_schema()


def test_sqlite_ignores_the_schema_setting(tmp_db, monkeypatch):
    monkeypatch.setenv("DB_SCHEMA", "friend")
    assert db.backend_name() == "SQLite (local file)"
    assert not db.query("SELECT COUNT(*) AS n FROM exercises").empty


class FakeCursor:
    def __init__(self, log, current):
        self.log, self.current, self._row = log, current, None

    def execute(self, sql):
        self.log.append(sql)
        if sql.startswith("SET search_path"):
            self.current[0] = sql.split('"')[1]
        if sql == "SELECT current_schema()":
            self._row = (self.current[0],)

    def fetchone(self):
        return self._row

    def close(self):
        pass


class FakeConn:
    def __init__(self, stuck_in=None):
        self.log, self.current, self.commits, self.closed = [], ["public"], 0, False
        self.stuck_in = stuck_in

    def cursor(self):
        cur = FakeCursor(self.log, self.current)
        if self.stuck_in:  # a pooler that ignores the SET
            real = cur.execute
            cur.execute = lambda sql: real(sql) if not sql.startswith("SET") else self.log.append(sql)
        return cur

    def commit(self):
        self.commits += 1

    def close(self):
        self.closed = True


def test_every_connection_is_pointed_at_the_persons_schema_first():
    conn = FakeConn()
    db.use_schema("u_friend")(conn, None)
    assert conn.log[:2] == ['CREATE SCHEMA IF NOT EXISTS "u_friend"', 'SET search_path TO "u_friend"']
    assert conn.current == ["u_friend"] and conn.commits == 1


def test_a_connection_that_cannot_switch_fails_instead_of_using_the_wrong_tables():
    conn = FakeConn(stuck_in="public")
    with pytest.raises(RuntimeError, match="Could not switch"):
        db.use_schema("u_friend")(conn, None)
    assert conn.closed


def test_unsafe_schema_names_never_reach_sql():
    for bad in ('x"; DROP SCHEMA public; --', "Upper", "9lives", ""):
        with pytest.raises(ValueError):
            db.use_schema(bad)


def test_the_listener_is_attached_before_the_first_connection(monkeypatch):
    """The earlier bug: the schema was created on a connection opened before the hook existed."""
    from sqlalchemy import create_engine, event

    order = []
    real_listen = event.listen
    monkeypatch.setattr(db, "create_engine", lambda *a, **k: (order.append("engine"), create_engine("sqlite://"))[1])
    monkeypatch.setattr(db.event, "listen", lambda *a, **k: (order.append("listen"), real_listen(*a, **k))[1])
    monkeypatch.setattr(db.metadata, "create_all", lambda eng: order.append("create_all"))
    monkeypatch.setattr(db, "sync_seed_exercises", lambda eng: None)
    monkeypatch.setattr(db, "sync_seed_foods", lambda eng: None)
    db._engine.__wrapped__("postgresql+psycopg2://u:p@h/db", "u_friend", None)
    assert order.index("engine") < order.index("listen") < order.index("create_all")  # SQLAlchemy adds listeners of its own too
