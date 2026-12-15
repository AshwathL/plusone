from datetime import date

import pandas as pd
import streamlit as st

from plusone import calc, charts, store, ui

settings = store.get_settings()
units = ui.get_units(settings)
log = store.body_frame()
today = ui.today()
profile_ok = store.profile_complete(settings)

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

    notes = st.text_input("Notes (optional)", key="bl_notes", placeholder="e.g. morning, fasted")
    if st.button("Save entry", type="primary", icon=":material/save:", width="stretch"):
        if mode == "Skinfolds" and bf_pct is None:
            st.error("Fill in every skinfold site, or switch to Weight only.", icon=":material/error:")
        else:
            store.save_body_entry(
                day, units.to_kg(weight), bf_pct, method, sites or None, float(calories) if calories else None, notes
            )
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

    bf = d.dropna(subset=["bf_pct"]).assign(**{"Body fat %": lambda x: x["bf_pct"]})
    if len(bf):
        st.markdown("#### Body fat")
        charts.line_chart(
            bf, "day", [{"y": "Body fat %", "name": "Body fat %"}], alt="Measured body fat percentage over time with your goal marked",
            key="bf_chart", y_label="%", mark_y=float(settings["goal_bf"]), mark_label=f"Goal {settings['goal_bf']:g}%",
        )
        comp_df = bf.assign(
            **{
                f"Fat mass ({units.label})": (bf["weight_kg"] * bf["bf_pct"] / 100).map(units.disp).round(2),
                f"Lean mass ({units.label})": (bf["weight_kg"] * (1 - bf["bf_pct"] / 100)).map(units.disp).round(2),
            }
        )
        if len(bf) >= 2:
            st.markdown("#### Fat mass and lean mass")
            charts.line_chart(
                comp_df, "day", [{"y": f"Fat mass ({units.label})"}, {"y": f"Lean mass ({units.label})"}],
                alt="Fat mass and lean mass over time; the goal is falling fat mass with steady lean mass", key="comp_chart",
            )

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
        editor_df, key="body_editor", hide_index=True, disabled=["Date"], num_rows="fixed",
        column_config={
            "Date": st.column_config.DateColumn(format="DD MMM YY"),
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
