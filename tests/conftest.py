import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


@pytest.fixture()
def tmp_db(tmp_path, monkeypatch):
    """Fresh SQLite database per test."""
    import streamlit as st

    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path / 'test.db'}")
    st.cache_resource.clear()
    yield tmp_path / "test.db"
    st.cache_resource.clear()
