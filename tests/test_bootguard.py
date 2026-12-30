import os
import sys
import time

import bootguard


def make_root(tmp_path):
    (tmp_path / "plusone").mkdir()
    (tmp_path / "app_pages").mkdir()
    (tmp_path / "plusone" / "x.py").write_text("A = 1")
    return tmp_path


def test_old_modules_are_dropped_when_the_code_changes(tmp_path):
    import streamlit as st

    st.cache_resource.clear()
    root = make_root(tmp_path)
    sys.modules.pop("plusone.fake_marker", None)
    stale = type(sys)("plusone.fake_marker")
    sys.modules["plusone.fake_marker"] = stale  # something imported before the guard ever ran: must be from older code
    try:
        assert bootguard.refresh_if_code_changed(root) is True
        assert "plusone.fake_marker" not in sys.modules
        sys.modules["plusone.fake_marker"] = stale
        assert bootguard.refresh_if_code_changed(root) is False  # nothing changed since, so leave them alone
        assert "plusone.fake_marker" in sys.modules
        later = time.time() + 5
        os.utime(root / "plusone" / "x.py", (later, later))  # a push updated a file
        assert bootguard.refresh_if_code_changed(root) is True
        assert "plusone.fake_marker" not in sys.modules
    finally:
        sys.modules.pop("plusone.fake_marker", None)
        st.cache_resource.clear()


def test_a_fresh_server_start_drops_nothing(tmp_path):
    import streamlit as st

    st.cache_resource.clear()
    for name in [m for m in sys.modules if m == "plusone" or m.startswith("plusone.")]:
        sys.modules.pop(name)  # a brand-new process has not imported plusone yet
    assert bootguard.refresh_if_code_changed(make_root(tmp_path)) is False
    st.cache_resource.clear()
