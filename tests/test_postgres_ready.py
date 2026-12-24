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
