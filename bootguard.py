"""Keeps a long-running server in step with new code.

Streamlit Cloud pulls a push into the running app without restarting it, and Python keeps the OLD copy of already-imported
modules. That mixes new pages with old helpers and crashes (AttributeError: module has no attribute ...). This notices
that the app's own files changed and drops the old copies so they are imported fresh. It lives outside the ``plusone``
package so it is never itself dropped.
"""

from __future__ import annotations

import sys
from pathlib import Path

import streamlit as st


@st.cache_resource
def _seen() -> dict:
    return {"fingerprint": None}


def fingerprint(root: Path) -> int:
    files = [*(root / "plusone").glob("*.py"), *(root / "app_pages").glob("*.py")]
    return max((p.stat().st_mtime_ns for p in files), default=0)


def _ours() -> list[str]:
    return [m for m in sys.modules if m == "plusone" or m.startswith("plusone.")]


def refresh_if_code_changed(root: Path | None = None) -> bool:
    """Call before importing ``plusone``. Returns True if old modules were dropped."""
    root = root or Path(__file__).resolve().parent
    now = fingerprint(root)
    seen = _seen()
    # Already imported before we recorded anything means they came from an older version of the code.
    changed = seen["fingerprint"] != now if seen["fingerprint"] is not None else bool(_ours())
    if changed:
        for name in _ours():
            del sys.modules[name]
        st.cache_resource.clear()  # engines and helpers were built from the old code
        seen = _seen()
    seen["fingerprint"] = now
    return changed
