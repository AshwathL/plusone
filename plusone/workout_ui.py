"""Widgets for the live workout screen."""

from __future__ import annotations

import time

import pandas as pd
import streamlit as st

from plusone import store, training
from plusone.ui import Units, fmt_day


def fmt_sets(sets: list[tuple[float, int]], units: Units) -> str:
    """[(80, 8), (80, 8), (80, 7)] -> '80 kg × 8, 8, 7' (groups consecutive equal weights)."""
    groups: list[tuple[float, list[int]]] = []
    for kg, reps in sets:
        if groups and abs(groups[-1][0] - kg) < 1e-6:
            groups[-1][1].append(int(reps))
        else:
            groups.append((float(kg), [int(reps)]))
    return " · ".join(f"{units.num(kg)} {units.label} × {', '.join(map(str, reps))}" for kg, reps in groups)


def _log_set(workout_id: int, we_id: int, exercise_id: int, wkey: str, rkey: str, warm_key: str, rest_sec: int, units: Units) -> None:
    weight = float(st.session_state[wkey])
    reps = int(st.session_state[rkey])
    if reps <= 0:
        st.toast("Enter at least 1 rep to log a set.", icon=":material/error:")
        return
    warm = bool(st.session_state.get(warm_key, False))
    store.log_set(workout_id, we_id, exercise_id, units.to_kg(weight), reps, warm)
    st.session_state[warm_key] = False
    if not warm and rest_sec > 0:
        st.session_state.rest_until = time.time() + rest_sec
        st.session_state.rest_total = rest_sec


def _undo(we_id: int) -> None:
    store.undo_last_set(we_id)


def _remove(we_id: int) -> None:
    store.remove_workout_exercise(we_id)


def exercise_card(workout_id: int, we, logged: pd.DataFrame, last: dict | None, units: Units) -> None:
    mine = logged[logged["workout_exercise_id"] == we.id]
    working = mine[mine["warmup"] == 0]
    done = len(working)
    complete = done >= we.sets

    suggestion = None
    if last:
        suggestion = training.suggest_next(last["sets"], int(we.sets), int(we.rep_min), int(we.rep_max), float(we.increment_kg))

    wkey, rkey, warm_key = f"w_{we.id}", f"r_{we.id}", f"warm_{we.id}"
    if not mine.empty:
        last_logged = working.iloc[-1] if not working.empty else mine.iloc[-1]
        default_w, default_r = float(last_logged["weight_kg"]), int(last_logged["reps"])
    elif suggestion:
        default_w, default_r = suggestion.weight_kg, suggestion.reps
    else:
        default_w, default_r = 0.0, int(we.rep_min)

    with st.container(border=True):
        with st.container(horizontal=True, vertical_alignment="center"):
            st.markdown(f"**{we.name}**")
            st.badge(
                f"{done}/{we.sets} sets", color="green" if complete else "gray",
                icon=":material/check:" if complete else None,
            )
        st.caption(f"{we.muscle} · {we.sets} × {we.rep_min}–{we.rep_max} reps")

        if last:
            st.caption(f":material/history: Last ({fmt_day(pd.Timestamp(last['day']))}): {fmt_sets(last['sets'], units)}")
        if suggestion and mine.empty:
            icon = ":material/trending_up:" if suggestion.increased else ":material/flag:"
            st.markdown(
                f":green-badge[{icon} Target {units.num(suggestion.weight_kg)} {units.label} × {suggestion.reps}]",
            )
            st.caption(suggestion.reason)

        if not mine.empty:
            lines = []
            n = 0
            for r in mine.itertuples():
                if r.warmup:
                    lines.append(f":gray[W] &nbsp; {units.num(r.weight_kg)} {units.label} × {r.reps} :gray[warm-up]")
                else:
                    n += 1
                    lines.append(f"**{n}** &nbsp; {units.num(r.weight_kg)} {units.label} × **{r.reps}**")
            st.markdown("  \n".join(lines))

        with st.form(f"form_{we.id}", border=False, clear_on_submit=False):
            c1, c2 = st.columns(2, wrap=False, gap="small")
            c1.number_input(
                f"Weight ({units.label})", 0.0, 1500.0, units.disp(default_w), step=units.step(float(we.increment_kg)),
                format="%g", key=wkey,
            )
            c2.number_input("Reps", 0, 200, default_r, step=1, key=rkey)
            st.checkbox("Warm-up set (not counted)", key=warm_key)
            st.form_submit_button(
                "Log set", type="primary", icon=":material/check:", width="stretch",
                on_click=_log_set, args=(workout_id, int(we.id), int(we.exercise_id), wkey, rkey, warm_key, int(we.rest_sec), units),
            )

        with st.container(horizontal=True):
            st.button("Undo last", key=f"undo_{we.id}", icon=":material/undo:", type="tertiary", on_click=_undo, args=(int(we.id),), disabled=mine.empty)
            st.button("Remove", key=f"rm_{we.id}", icon=":material/delete:", type="tertiary", on_click=_remove, args=(int(we.id),))


@st.fragment(run_every="1s")
def rest_timer() -> None:
    until = st.session_state.get("rest_until")
    if not until:
        return
    left = until - time.time()
    total = max(int(st.session_state.get("rest_total", 90)), 1)
    if left <= -4:
        st.session_state.rest_until = None
        return
    with st.container(border=True):
        with st.container(horizontal=True, vertical_alignment="center"):
            if left > 0:
                m, s = divmod(int(left) + 1, 60)
                st.markdown(f"**:material/timer: Rest {m}:{s:02d}**")
            else:
                st.markdown("**:material/play_arrow: Rest over, next set**")
            st.space("stretch")
            if st.button("Skip", key="skip_rest", type="tertiary", icon=":material/skip_next:"):
                st.session_state.rest_until = None
                return
        st.progress(min(max(1 - left / total, 0.0), 1.0), text="Resting" if left > 0 else "Ready")
