"""Searchable exercise picker that also lets you type a brand-new exercise on the spot."""

from __future__ import annotations

import streamlit as st

from plusone import seed, store
from plusone.ui import Units


def _k(prefix: str, name: str) -> str:
    return f"{prefix}_{name}"


def render(prefix: str, units: Units) -> None:
    """Draw the picker. Type to search; type something new and press Enter to create it."""
    lib = store.list_exercises()
    names = lib["name"].tolist()
    muscle = dict(zip(lib["name"], lib["muscle"], strict=True))
    choice = st.selectbox(
        "Exercise", names, index=None, accept_new_options=True, key=_k(prefix, "ex"),
        placeholder="Search, or type a new exercise…",
        format_func=lambda n: f"{n} · {muscle[n]}" if n in muscle else str(n),
    )
    typed = (choice or "").strip()
    if typed and typed.lower() not in {n.lower() for n in names}:
        st.caption(f":material/add_circle: **{typed}** isn't in the library yet. Add a few details and it's saved for next time.")
        a, b = st.columns(2, wrap=False)
        a.selectbox("Muscle group", seed.MUSCLES, key=_k(prefix, "muscle"))
        b.selectbox("Equipment", seed.EQUIPMENT, key=_k(prefix, "equip"))
        st.number_input(
            f"Smallest weight jump ({units.label})", 0.25, 50.0, 2.5 if units.system == "kg" else 5.0,
            step=0.25, key=_k(prefix, "step"),
        )


def is_ready(prefix: str) -> bool:
    return bool((st.session_state.get(_k(prefix, "ex")) or "").strip())


def resolve(prefix: str, units: Units) -> int:
    """Return the chosen exercise's id, creating it first if the name is new. Raises ValueError with a friendly message."""
    name = (st.session_state.get(_k(prefix, "ex")) or "").strip()
    if not name:
        raise ValueError("Pick an exercise first.")
    lib = store.list_exercises()
    match = lib[lib["name"].str.lower() == name.lower()]
    if not match.empty:
        return int(match["id"].iloc[0])
    step_kg = units.to_kg(float(st.session_state.get(_k(prefix, "step"), 2.5)))
    return store.add_exercise(
        name, st.session_state.get(_k(prefix, "muscle"), seed.MUSCLES[0]), st.session_state.get(_k(prefix, "equip"), seed.EQUIPMENT[-1]), step_kg
    )


def reset(prefix: str) -> None:
    for part in ("ex", "muscle", "equip", "step"):
        st.session_state.pop(_k(prefix, part), None)
