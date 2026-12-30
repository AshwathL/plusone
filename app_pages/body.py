from datetime import date, timedelta

import pandas as pd
import streamlit as st

from plusone import calc, charts, store, training, ui

settings = store.get_settings()
units = ui.get_body_units(settings)  # body weight; gym weights use ui.get_units
log = store.body_frame()
today = ui.today()
profile_ok = store.profile_complete(settings)
tape = store.tape_frame()
length_unit, per_cm = ("in", 1 / 2.54) if units.system == "lb" else ("cm", 1.0)

view = st.segmented_control("View", ["Log", "Trends", "Entries"], default="Log", required=True, key="body_view", label_visibility="collapsed")

# --------------------------------------------------------------------------- #
if view == "Log":
    if not profile_ok:
        with st.container(border=True):
            st.markdown("**Set up your profile to calculate body fat**")
            st.caption("The skinfold equations need your sex and age. Weight-only entries work without it.")
            if st.button("Set up profile", icon=":material/person:", type="primary"):
                ui.profile_dialog()

    day = st.date_input("Date", value=today, max_value=today, key="bl_day")
    last_w = float(log["weight_kg"].iloc[-1]) if not log.empty else 75.0
    existing = log[log["day"] == pd.Timestamp(day)]
    if not existing.empty:
        st.caption(":material/info: You already have an entry for this day. Saving replaces it.")
        last_w = float(existing["weight_kg"].iloc[0])

    weight = st.number_input(f"Body weight ({units.label})", 20.0, 400.0, round(units.disp(last_w), 1), step=0.1, format="%.1f", key="bl_weight")
    calories = st.number_input(
        "Calories eaten that day (optional)", 0, 10000, 0, step=50, key="bl_cal",
        help="Log this for 2+ weeks and PlusOne can work out your real TDEE from how your weight responds.",
    )

    mode = st.segmented_control("Body fat", ["Weight only", "Skinfolds", "Enter %"], default="Weight only", required=True, key="bl_mode")
    bf_pct: float | None = None
    method: str | None = None
    sites: dict[str, float] = {}

    if mode == "Skinfolds":
        if not profile_ok:
            st.warning("Add your profile first, since the equations depend on sex and age.", icon=":material/person:")
        else:
            sex = settings["sex"]
            age = calc.age_on(date.fromisoformat(settings["birthdate"]), day)
            method = st.selectbox(
                "Equation", list(calc.METHOD_LABELS), format_func=lambda k: calc.METHOD_LABELS[k], key="bl_method",
                help="Jackson–Pollock 7-site is the most common for lifters. Use fewer sites if you can't reach them all.",
            )
            needed = calc.method_sites(method, sex)
            with st.expander("How to measure well", icon=":material/straighten:"):
                st.markdown(
                    "- Measure on the **right side**, standing relaxed, ideally at the same time of day.\n"
                    "- Pinch the skin and fat firmly, place the caliper ~1 cm away, read after ~2 seconds.\n"
                    "- Take **2–3 readings per site** and enter the median (or average).\n"
                    "- Measure before training, not after (a pump inflates folds).\n"
                    "- Same person, same caliper, every time: consistency matters more than the absolute number."
                )
            cols = st.columns(2, wrap=False)
            for i, site in enumerate(needed):
                sites[site] = cols[i % 2].number_input(
                    f"{calc.SITE_LABELS[site]} (mm)", 0.0, 80.0, 0.0, step=0.5, format="%.1f", key=f"sk_{method}_{site}",
                    help=calc.SITE_HOWTO[site],
                )
            if all(v > 0 for v in sites.values()):
                bf_pct = calc.body_fat_pct(method, sex, age, sites)
                w_kg = units.to_kg(weight)
                with st.container(border=True):
                    st.caption(f"Sum of {len(needed)} skinfolds: {sum(sites.values()):.1f} mm · age {age:.1f}")
                    with st.grid(3):
                        st.metric("Body fat", f"{bf_pct:.1f}%")
                        st.metric("Fat mass", f"{units.num(calc.fat_mass(w_kg, bf_pct))} {units.label}")
                        st.metric("Lean mass", f"{units.num(calc.lean_mass(w_kg, bf_pct))} {units.label}")
                    st.caption(f"{calc.bf_category(sex, bf_pct)} range. Skinfold estimates are typically within ±3–4% of lab methods, so watch the trend, not a single reading.")
            else:
                st.caption("Enter every site above to see your body fat.")
    elif mode == "Enter %":
        bf_pct = st.number_input("Body fat (%)", 3.0, 60.0, 15.0, step=0.1, format="%.1f", key="bl_bf_manual", help="From a DEXA scan, smart scale or another method.")
        method = "manual"

    with st.expander("Tape measurements (optional)", icon=":material/straighten:"):
        st.caption("Measure relaxed, at the same spot each time. Leave a box at 0 if you didn't measure it.")
        saved = tape[tape["day"] == pd.Timestamp(day)]
        girths: dict[str, float] = {}
        cols = st.columns(2, wrap=False)
        for i, (key, label) in enumerate(store.TAPE_SITES.items()):
            old = saved[key].iloc[0] if not saved.empty else None
            entered = cols[i % 2].number_input(
                f"{label} ({length_unit})", 0.0, 300.0, 0.0 if old is None or pd.isna(old) else round(float(old) * per_cm, 1),
                step=0.5, format="%.1f", key=f"tape_{key}_{day.isoformat()}",
            )
            girths[key] = entered / per_cm
    notes = st.text_input("Notes (optional)", key="bl_notes", placeholder="e.g. morning, fasted")
    if st.button("Save entry", type="primary", icon=":material/save:", width="stretch"):
        if mode == "Skinfolds" and bf_pct is None:
            st.error("Fill in every skinfold site, or switch to Weight only.", icon=":material/error:")
        else:
            store.save_body_entry(
                day, units.to_kg(weight), bf_pct, method, sites or None, float(calories) if calories else None, notes
            )
            store.save_tape(day, girths)
            st.toast("Entry saved.", icon=":material/check:")
            st.rerun()

# --------------------------------------------------------------------------- #
elif view == "Trends":
    if log.empty:
        st.info("Log your weight on the Log tab to see trends.", icon=":material/monitor_weight:", title="No entries yet")
        st.stop()

    comp = calc.latest_composition(log, pd.Timestamp(today))
    assert comp is not None
    rate = calc.weekly_rate_kg(log)
    d = log.assign(
        Weight=log["weight_kg"].map(units.disp).round(2),
        Trend=calc.trend_weights(log).map(units.disp).round(2),
    )

    with st.grid(2):
        st.metric("Trend weight", f"{units.num(comp.weight_kg)} {units.label}", border=True, height="stretch")
        if rate is None:
            st.metric("Weekly change", "—", border=True, height="stretch", delta="needs 4+ weigh-ins over 10+ days", delta_color="off")
        else:
            st.metric(
                "Weekly change", f"{units.num(rate, 2)} {units.label}", border=True, height="stretch",
                delta=f"{rate / comp.weight_kg * 100:+.2f}% of bodyweight", delta_color="off",
            )
        if comp.bf_pct is not None:
            suffix = " (est.)" if comp.estimated else ""
            st.metric("Body fat" + suffix, f"{comp.bf_pct:.1f}%", border=True, height="stretch",
                      delta=f"measured {comp.age_days} days ago" if comp.estimated else None, delta_color="off")
            st.metric("Lean mass", f"{units.num(comp.lean_kg or 0)} {units.label}", border=True, height="stretch")
        else:
            st.metric("Body fat", "—", border=True, height="stretch", delta="add skinfolds or a % entry", delta_color="off")
            st.metric("Lean mass", "—", border=True, height="stretch")

    st.markdown("#### Weight")
    charts.line_chart(
        d, "day", [{"y": "Weight", "name": "Daily weigh-in", "kind": "scatter"}, {"y": "Trend", "name": "Trend", "smooth": True}],
        alt=f"Daily body weight and smoothed trend in {units.label}", key="weight_chart", y_label=units.label,
    )
    st.caption("The trend line smooths out water and food noise. Judge progress by the trend, not by single mornings.")

    # --- the journey so far ------------------------------------------------- #
    st.markdown("#### Your progress")
    periods = {"4 weeks": 28, "12 weeks": 84, "All time": None}
    period = st.segmented_control("Period", list(periods), default="All time", required=True, key="journey_period")
    days = periods[period]
    since = None if days is None else pd.Timestamp(today - timedelta(days=days))
    change = calc.body_change(log, since)

    def signed(kg: float) -> str:
        return f"{units.disp(kg):+.1f} {units.label}"

    if change is None:
        st.info("Take skinfolds (or enter a body-fat %) on two different days in this period to see how much fat you've lost and muscle you've held or gained.",
                icon=":material/straighten:")
    else:
        with st.grid(2):
            st.metric("Weight", signed(change["weight_kg"]), border=True)
            st.metric("Body fat", f"{change['bf_points']:+.1f} points", border=True)
            st.metric("Fat mass", signed(change["fat_kg"]), border=True)
            st.metric("Lean mass", signed(change["lean_kg"]), border=True)
        st.markdown(calc.read_change(change))
        st.caption(f"{change['from']:%d %b} to {change['to']:%d %b %Y}, {change['readings']} measurements. Lean mass is muscle plus water, glycogen and organs, "
                   "and caliper readings can be a few percent off, so trust a trend over several measurements more than any single change.")

    strength = training.strength_change(store.sets_frame(), since)
    if not strength.empty:
        up = int((strength["pct"] > 0.5).sum())
        st.markdown(f"**Strength:** {up} of {len(strength)} lifts are up, typically {strength['pct'].median():+.1f}% in estimated 1-rep max.")
        st.caption("Getting stronger while lean mass holds or rises is the best sign you're building or keeping muscle.")

    bf = d.dropna(subset=["bf_pct"]).assign(**{"Body fat %": lambda x: x["bf_pct"]})
    if len(bf):
        st.markdown("#### Body fat")
        charts.line_chart(
            bf, "day", [{"y": "Body fat %", "name": "Body fat %"}], alt="Measured body fat percentage over time with your goal marked",
            key="bf_chart", y_label="%", mark_y=float(settings["goal_bf"]), mark_label=f"Goal {settings['goal_bf']:g}%",
        )
        lean_col, fat_col = f"Lean mass ({units.label})", f"Fat mass ({units.label})"
        comp_df = bf.assign(**{
            fat_col: (bf["weight_kg"] * bf["bf_pct"] / 100).map(units.disp).round(2),
            lean_col: (bf["weight_kg"] * (1 - bf["bf_pct"] / 100)).map(units.disp).round(2),
        })
        if len(bf) >= 2:
            st.markdown("#### Lean mass (muscle)")
            charts.line_chart(comp_df, "day", [{"y": lean_col}], alt="Lean mass over time", key="lean_chart", y_label=units.label)
            st.markdown("#### Fat mass")
            charts.line_chart(comp_df, "day", [{"y": fat_col}], alt="Fat mass over time", key="fat_chart", y_label=units.label)

    measured_sites = [k for k in store.TAPE_SITES if not tape.empty and tape[k].notna().any()]
    if measured_sites:
        st.markdown("#### Tape measurements")
        site = st.segmented_control("Measurement", measured_sites, format_func=store.TAPE_SITES.get, default=measured_sites[0],
                                    required=True, key="tape_site", wrap=True)
        rows = tape.dropna(subset=[site])
        label = f"{store.TAPE_SITES[site]} ({length_unit})"
        rows = rows.assign(**{label: (rows[site] * per_cm).round(1)})
        first, last = float(rows[label].iloc[0]), float(rows[label].iloc[-1])
        st.caption(f"{last:g} {length_unit} now, {last - first:+.1f} {length_unit} since {rows['day'].iloc[0]:%d %b %Y}.")
        charts.line_chart(rows, "day", [{"y": label}], alt=f"{store.TAPE_SITES[site]} measurement over time", key="tape_chart", y_label=length_unit)

# --------------------------------------------------------------------------- #
else:
    if log.empty:
        st.caption("No entries yet.")
        st.stop()
    show = log.sort_values("day", ascending=False)
    editor_df = pd.DataFrame(
        {
            "Date": show["day"].dt.date,
            f"Weight ({units.label})": show["weight_kg"].map(lambda v: round(units.disp(v), 2)),
            "Body fat %": show["bf_pct"],
            "Calories": show["calories"],
            "Delete": False,
        }
    )
    edited = st.data_editor(
        editor_df, key="body_editor", hide_index=True, num_rows="fixed",
        column_config={
            "Date": st.column_config.DateColumn(format="DD MMM YY", max_value=today, help="Double-click to correct the date of an entry."),
            "Body fat %": st.column_config.NumberColumn(min_value=3.0, max_value=60.0, format="%.1f"),
            "Calories": st.column_config.NumberColumn(min_value=0, max_value=10000, format="%d"),
            "Delete": st.column_config.CheckboxColumn(width="small"),
        },
        alt="Editable list of body weight, body fat and calorie entries, newest first",
    )

    def save_entries() -> None:
        state = st.session_state["body_editor"]
        to_delete: list[int] = []
        for idx, change in state.get("edited_rows", {}).items():
            row = show.iloc[int(idx)]
            if change.get("Delete"):
                to_delete.append(int(row["id"]))
                continue
            if change.get("Date"):
                try:
                    store.move_body_entry(int(row["id"]), date.fromisoformat(str(change["Date"])[:10]))
                except ValueError as e:
                    st.toast(str(e), icon=":material/error:")
                    continue
            w = change.get(f"Weight ({units.label})", units.disp(row["weight_kg"]))
            bf = change.get("Body fat %", row["bf_pct"])
            cal = change.get("Calories", row["calories"])
            store.update_body_entry(
                int(row["id"]), units.to_kg(float(w)), None if pd.isna(bf) or bf is None else float(bf),
                None if pd.isna(cal) or cal is None else float(cal), row["notes"],
            )
        store.delete_body_entries(to_delete)
        st.toast("Entries updated.", icon=":material/check:")

    st.button("Save changes", icon=":material/check:", type="primary", on_click=save_entries)
