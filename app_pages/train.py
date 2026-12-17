import time

import pandas as pd
import streamlit as st

from plusone import picker, seed, store, training, ui, workout_ui

settings = store.get_settings()
units = ui.get_units(settings)
active = store.active_workout()


# --- callbacks -------------------------------------------------------------- #
def start(routine_id: int | None) -> None:
    store.start_workout(routine_id, ui.today())
    st.session_state.pop("summary", None)
    st.session_state.rest_until = None


def use_template(name: str) -> None:
    store.apply_template(name)


def finish(workout_id: int) -> None:
    sets = store.workout_sets(workout_id)
    working = sets[sets["warmup"] == 0]
    if working.empty:
        store.discard_workout(workout_id)
        st.toast("Empty workout discarded.", icon=":material/delete:")
        return
    wo = store.active_workout() or {}
    notes = st.session_state.get("wk_notes", "")
    prs = store.workout_prs(workout_id)
    store.finish_workout(workout_id, notes)
    started = pd.Timestamp(wo["started_at"], tz="UTC")
    minutes = int((pd.Timestamp.now(tz="UTC") - started).total_seconds() // 60)
    next_up = []
    for we in store.workout_exercises(workout_id).itertuples():
        mine = working[working["workout_exercise_id"] == we.id]
        if mine.empty:
            continue
        nxt = training.suggest_next(
            [(float(w), int(r)) for w, r in zip(mine["weight_kg"], mine["reps"], strict=True)],
            int(we.sets), int(we.rep_min), int(we.rep_max), float(we.increment_kg), settings["progress_rule"], we.equipment == "Assisted",
        )
        if nxt:
            next_up.append({"name": we.name, "text": f"{workout_ui.weight_text(nxt.weight_kg, units, we.equipment == 'Assisted')} × {nxt.reps}+", "up": nxt.increased})
    st.session_state.summary = {
        "next_up": next_up,
        "name": wo.get("name", "Workout"),
        "minutes": minutes,
        "sets": int(len(working)),
        "volume_kg": float((working["weight_kg"].clip(lower=0) * working["reps"]).sum()),  # assistance isn't lifted weight
        "prs": prs,
    }
    st.session_state.rest_until = None
    st.session_state.pop("wk_notes", None)


@st.dialog("Discard this workout?")
def confirm_discard(workout_id: int) -> None:
    st.write("All sets logged in this workout will be deleted.")
    with st.container(horizontal=True):
        if st.button("Discard", type="primary", icon=":material/delete:"):
            store.discard_workout(workout_id)
            st.session_state.rest_until = None
            st.rerun()
        if st.button("Keep training", icon=":material/arrow_back:"):
            st.rerun()


# --- active workout --------------------------------------------------------- #
if active:
    wid = int(active["id"])
    exs = store.workout_exercises(wid)
    logged = store.workout_sets(wid)
    started = pd.Timestamp(active["started_at"], tz="UTC")
    mins = int((pd.Timestamp.now(tz="UTC") - started).total_seconds() // 60)

    working = logged[logged["warmup"] == 0]
    planned = int(exs["sets"].sum()) if not exs.empty else 0
    st.subheader(active["name"])
    st.caption(f"Started {mins} min ago · {len(working)} sets logged" + (f" of {planned} planned" if planned else ""))
    if planned:
        st.progress(min(len(working) / planned, 1.0), text=f"{len(working)}/{planned} planned sets")

    history = store.last_sessions(exs["exercise_id"].astype(int).tolist(), wid) if not exs.empty else {}
    if exs.empty:
        st.info("This workout is empty. Add an exercise below to start logging.", icon=":material/add_circle:")
    for we in exs.itertuples():
        workout_ui.exercise_card(wid, we, logged, history.get(int(we.exercise_id)), units, settings["progress_rule"])

    with st.popover("Add exercise", icon=":material/add:", width="stretch"):
        picker.render("adhoc", units)
        c1, c2 = st.columns(2, wrap=False)
        n_sets = c1.number_input("Sets", 1, 10, 3, key="adhoc_sets")
        rest = c2.number_input("Rest (s)", 0, 600, int(settings["rest_default"]), step=15, key="adhoc_rest")
        c3, c4 = st.columns(2, wrap=False)
        lo = c3.number_input("Min reps", 1, 50, 8, key="adhoc_lo")
        hi = c4.number_input("Max reps", 1, 50, 12, key="adhoc_hi")
        if st.button("Add to workout", type="primary", icon=":material/add:", disabled=not picker.is_ready("adhoc"), width="stretch"):
            try:
                ex_id = picker.resolve("adhoc", units)
            except ValueError as e:
                st.error(str(e), icon=":material/error:")
            else:
                store.add_workout_exercise(wid, ex_id, int(n_sets), int(lo), int(max(hi, lo)), int(rest))
                picker.reset("adhoc")
                st.rerun()

    st.text_area("Workout notes", key="wk_notes", placeholder="How did it feel? Anything to remember next time?")
    st.button("Finish workout", type="primary", icon=":material/flag:", width="stretch", on_click=finish, args=(wid,))
    if st.button("Discard workout", type="tertiary", icon=":material/delete:"):
        confirm_discard(wid)

    if st.session_state.get("rest_until") and st.session_state.rest_until > time.time() - 4:
        with st.bottom:
            workout_ui.rest_timer()

# --- no active workout ------------------------------------------------------ #
else:
    summary = st.session_state.get("summary")
    if summary:
        with st.container(border=True):
            st.subheader(f"{summary['name']} complete", icon=":material/celebration:")
            cols = st.columns(3, wrap=False)
            cols[0].metric("Time", f"{summary['minutes']} min")
            cols[1].metric("Sets", summary["sets"])
            cols[2].metric("Volume", f"{round(units.disp(summary['volume_kg'])):,} {units.label}")
            if summary["prs"]:
                st.markdown("**New personal records**")
                for pr in summary["prs"]:
                    st.markdown(f":material/emoji_events: {pr['name']}: {pr['kind'].lower()} **{units.num(pr['value'])} {units.label}**")
            else:
                st.caption("No new records this time. Consistent sessions are what compound.")
            if summary.get("next_up"):
                st.markdown("**Next time**")
                for item in summary["next_up"]:
                    st.markdown(f"{':material/trending_up:' if item['up'] else ':material/flag:'} {item['name']}: **{item['text']}**")
            if st.button("Done", icon=":material/check:", key="dismiss_summary"):
                st.session_state.pop("summary", None)
                st.rerun()

    routines = store.list_routines()
    if routines.empty:
        st.markdown("#### Pick a starter plan")
        st.caption("You can change every exercise, set and rep range afterwards on the Routines page. Restoring a backup? Use Settings → Restore.")
        for name, tpl in seed.TEMPLATES.items():
            with st.container(border=True):
                st.markdown(f"**{name}**")
                st.caption(tpl["blurb"])
                st.markdown(" ".join(f":gray-badge[{r}]" for r in tpl["routines"]))
                st.button("Use this plan", key=f"tpl_{name}", icon=":material/add:", on_click=use_template, args=(name,))
        st.button("Quick workout (no routine)", icon=":material/bolt:", type="tertiary", on_click=start, args=(None,))
    else:
        order = store.routine_order()  # next one first; the one you just finished goes to the bottom
        by_id = routines.set_index("id")
        for i, rid in enumerate(order):
            ex = store.routine_exercises(int(rid))
            with st.container(border=True):
                if i == 0:
                    st.badge("Up next", icon=":material/arrow_forward:", color="orange")
                st.markdown(f"**{by_id.loc[rid, 'name']}**")
                if ex.empty:
                    st.caption("No exercises yet. Add some on the Routines page.")
                elif i == 0:
                    past = store.last_sessions(ex["exercise_id"].astype(int).tolist(), 0)
                    for r in ex.itertuples():
                        nxt = training.suggest_next(
                            past[int(r.exercise_id)]["sets"], int(r.sets), int(r.rep_min), int(r.rep_max), float(r.increment_kg),
                            settings["progress_rule"], r.equipment == "Assisted",
                        ) if int(r.exercise_id) in past else None
                        goal = f"{workout_ui.weight_text(nxt.weight_kg, units, r.equipment == 'Assisted')} × {nxt.reps}+" if nxt else f"{r.sets} × {r.rep_min}–{r.rep_max}, pick a weight"
                        st.markdown(f"{'⬆ ' if nxt and nxt.increased else ''}{r.name} · :gray[{goal}]")
                else:
                    st.caption(" · ".join(ex["name"].head(6)) + (" …" if len(ex) > 6 else ""))
                st.button(
                    "Start workout" if i == 0 else "Start", key=f"start_{rid}", icon=":material/play_arrow:",
                    type="primary" if i == 0 else "secondary", width="stretch" if i == 0 else "content",
                    on_click=start, args=(int(rid),), disabled=ex.empty,
                )
        st.button("Quick workout (no routine)", icon=":material/bolt:", type="tertiary", on_click=start, args=(None,))

        history = store.recent_workouts(5)
        if not history.empty:
            st.markdown("#### Recent")
            for r in history.itertuples():
                with st.container(horizontal=True, vertical_alignment="center"):
                    st.markdown(f"**{r.name}**")
                    st.caption(f"{ui.fmt_day(pd.Timestamp(r.day))} · {r.n_sets} sets · {round(units.disp(r.volume)):,} {units.label}")
