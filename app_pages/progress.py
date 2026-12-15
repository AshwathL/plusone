import pandas as pd
import streamlit as st

from plusone import charts, store, training, ui

settings = store.get_settings()
units = ui.get_units(settings)
frame = store.sets_frame()

if frame.empty:
    st.info("Finish your first workout and your strength trends, records and volume will show up here.", icon=":material/show_chart:", title="Nothing to chart yet")
    st.stop()

view = st.segmented_control("View", ["Overview", "Exercise", "History"], default="Overview", required=True, key="prog_view", label_visibility="collapsed")


def week_start(days: pd.Series) -> pd.Series:
    return days - pd.to_timedelta(days.dt.day_of_week, unit="D")


# --------------------------------------------------------------------------- #
if view == "Overview":
    frame = frame.assign(volume=frame["weight_kg"] * frame["reps"], week=week_start(frame["day"]))
    this_week = pd.Timestamp(ui.today()) - pd.Timedelta(days=ui.today().weekday())
    last_week = this_week - pd.Timedelta(days=7)
    cur = frame[frame["week"] == this_week]
    prev = frame[frame["week"] == last_week]

    def delta(a: float, b: float) -> str | None:
        return None if not b else f"{(a - b) / b * 100:+.0f}% vs last week"

    with st.grid(2):
        st.metric("Workouts this week", cur["workout_id"].nunique(), border=True, height="stretch",
                  delta=cur["workout_id"].nunique() - prev["workout_id"].nunique() if len(prev) else None, delta_description="vs last week")
        st.metric("Volume this week", f"{round(units.disp(cur['volume'].sum())):,} {units.label}", border=True, height="stretch",
                  delta=delta(cur["volume"].sum(), prev["volume"].sum()))
        st.metric("Hard sets this week", len(cur), border=True, height="stretch", delta=len(cur) - len(prev) if len(prev) else None, delta_description="vs last week")
        st.metric("Sessions in 30 days", frame[frame["day"] >= pd.Timestamp(ui.today()) - pd.Timedelta(days=30)]["workout_id"].nunique(), border=True, height="stretch")

    st.markdown("#### Weekly volume")
    weekly = frame.groupby("week", as_index=False)["volume"].sum().tail(12)
    weekly["Volume"] = weekly["volume"].map(units.disp).round(0)
    weekly["Week of"] = weekly["week"].dt.strftime("%d %b")
    charts.bar_chart(weekly, "Week of", ["Volume"], alt=f"Total weekly training volume in {units.label} over the last {len(weekly)} weeks", key="vol_chart")

    st.markdown("#### Hard sets per muscle, this week")
    muscle = cur.groupby("muscle").size().rename("Sets").reset_index()
    if muscle.empty:
        st.caption("No sets logged yet this week.")
    else:
        muscle = muscle.sort_values("Sets", ascending=False)
        charts.bar_chart(muscle, "muscle", ["Sets"], alt="Hard sets completed per muscle group this week", key="muscle_chart", mark_y=10, mark_label="10 sets")
        st.caption("Around 10+ hard sets per muscle per week is a common target for muscle growth; you don't need to hit it every week.")

# --------------------------------------------------------------------------- #
elif view == "Exercise":
    recent_order = frame.sort_values("started_at").drop_duplicates("exercise_id", keep="last").sort_values("started_at", ascending=False)
    names = dict(zip(recent_order["exercise_id"], recent_order["name"], strict=True))
    ex_id = st.selectbox("Exercise", list(names), format_func=lambda i: names[i], key="prog_ex")
    mine = frame[frame["exercise_id"] == ex_id]
    summ = training.session_summary(mine)
    best = summ.loc[summ["e1rm"].idxmax()]

    with st.grid(2):
        st.metric("Best est. 1RM", f"{units.num(best['e1rm'])} {units.label}", border=True, height="stretch")
        st.metric("Heaviest set", f"{units.num(mine['weight_kg'].max())} {units.label}", border=True, height="stretch")
        st.metric("Sessions", len(summ), border=True, height="stretch")
        first, latest = summ["e1rm"].iloc[0], summ["e1rm"].iloc[-1]
        st.metric("Change in est. 1RM", f"{units.num(latest - first)} {units.label}", border=True, height="stretch",
                  delta=f"{(latest - first) / first * 100:+.1f}% since first session" if first else None)

    if len(summ) >= 2:
        chart_df = summ.assign(**{"Est. 1RM": summ["e1rm"].map(units.disp).round(1), "Top set weight": summ["top_weight"].map(units.disp).round(1)})
        st.markdown("#### Strength trend")
        charts.line_chart(
            chart_df, "day", [{"y": "Est. 1RM", "name": "Est. 1RM"}, {"y": "Top set weight", "name": "Top set weight", "kind": "scatter"}],
            alt=f"Estimated one-rep max and top set weight for {names[ex_id]} over time", key=f"e1rm_{ex_id}", y_label=units.label,
        )
        st.markdown("#### Volume per session")
        vol = summ.assign(Volume=summ["volume"].map(units.disp).round(0), Date=summ["day"].dt.strftime("%d %b"))
        charts.bar_chart(vol, "Date", ["Volume"], alt=f"Training volume per session for {names[ex_id]}", key=f"vol_{ex_id}", height=200)
    else:
        st.caption("Log this exercise in one more workout to unlock the trend charts.")

    st.markdown("#### Rep records")
    rows = []
    for reps in (1, 3, 5, 8, 10, 12):
        hit = mine[mine["reps"] >= reps]
        if not hit.empty:
            top = hit.sort_values(["weight_kg", "day"], ascending=[False, True]).iloc[0]
            rows.append({"Reps": f"{reps}+", f"Best weight ({units.label})": round(units.disp(top["weight_kg"]), 1), "Date": top["day"].strftime("%d %b %Y")})
    st.table(pd.DataFrame(rows), border="horizontal", hide_index=True) if rows else st.caption("No records yet.")

    st.markdown("#### Sessions")
    table = summ.sort_values("day", ascending=False).assign(
        Date=lambda d: d["day"].dt.strftime("%d %b %Y"),
        **{"Top set": lambda d: [f"{units.num(w)} {units.label} × {r}" for w, r in zip(d["top_weight"], d["top_reps"], strict=True)]},
        Sets=lambda d: d["sets"], Volume=lambda d: d["volume"].map(units.disp).round(0),
    )[["Date", "Top set", "Sets", "Volume"]]
    st.dataframe(table, hide_index=True, alt=f"Session history for {names[ex_id]}: date, top set, number of sets and volume")

# --------------------------------------------------------------------------- #
else:
    history = store.recent_workouts(15)
    if history.empty:
        st.caption("No finished workouts yet.")
    for w in history.itertuples():
        label = f"{ui.fmt_day(pd.Timestamp(w.day))} · {w.name} · {w.n_sets} sets"
        panel = st.expander(label, on_change="rerun", key=f"hist_{w.id}")
        if not panel.open:
            continue
        with panel:
            detail = store.workout_detail(int(w.id))
            editor_df = pd.DataFrame(
                {
                    "Exercise": detail["name"], "Set": detail["set_no"],
                    f"Weight ({units.label})": detail["weight_kg"].map(lambda v: round(units.disp(v), 2)),
                    "Reps": detail["reps"], "Delete": False,
                }
            )
            edited = st.data_editor(
                editor_df, key=f"ed_{w.id}", hide_index=True, disabled=["Exercise", "Set"], num_rows="fixed",
                column_config={"Delete": st.column_config.CheckboxColumn(width="small")},
                alt=f"Editable sets for {w.name} on {w.day}",
            )

            def save(workout_id: int = int(w.id), src: pd.DataFrame = detail, key: str = f"ed_{w.id}") -> None:
                new = st.session_state[key]
                for idx, change in new.get("edited_rows", {}).items():
                    set_id = int(src["set_id"].iloc[int(idx)])
                    if change.get("Delete"):
                        store.delete_set(set_id)
                        continue
                    wt = change.get(f"Weight ({units.label})", units.disp(src["weight_kg"].iloc[int(idx)]))
                    rp = change.get("Reps", src["reps"].iloc[int(idx)])
                    store.update_set(set_id, units.to_kg(float(wt)), int(rp))
                st.toast("Workout updated.", icon=":material/check:")

            def remove(workout_id: int = int(w.id)) -> None:
                store.delete_workout(workout_id)
                st.toast("Workout deleted.", icon=":material/delete:")

            with st.container(horizontal=True):
                st.button("Save changes", key=f"sv_{w.id}", icon=":material/check:", on_click=save)
                st.button("Delete workout", key=f"dl_{w.id}", icon=":material/delete:", type="tertiary", on_click=remove)
            if w.notes:
                st.caption(f"Notes: {w.notes}")
