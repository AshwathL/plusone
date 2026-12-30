from datetime import date, timedelta

import pandas as pd
import streamlit as st

from plusone import calc, charts, food, store, ui

settings = store.get_settings()
units = ui.get_body_units(settings)  # body weight; gym weights use ui.get_units
log = store.body_frame()
today = ui.today()


def persist(setting: str, widget_key: str, convert=None) -> None:
    value = st.session_state[widget_key]
    store.set_settings(**{setting: convert(value) if convert else value})


# --- gate: profile and a first weigh-in ------------------------------------- #
if not store.profile_complete(settings):
    with st.container(border=True):
        st.markdown("**Tell PlusOne about you**")
        st.caption("Sex, birth date, height and activity feed the calorie and body-fat equations.")
        if st.button("Set up profile", icon=":material/person:", type="primary"):
            ui.profile_dialog()
    st.stop()

comp = calc.latest_composition(log, pd.Timestamp(today))
if comp is None:
    with st.container(border=True):
        st.markdown("**Add your first weigh-in**")
        st.caption("Your plan is built from your current weight. Add skinfolds on the Body page for lean-mass-based numbers.")
        w_in = st.number_input(f"Body weight ({units.label})", 20.0, 400.0, 75.0 if units.system == "kg" else 165.0, step=0.1, format="%.1f", key="plan_first_w")
        if st.button("Save weight", type="primary", icon=":material/save:"):
            store.save_body_entry(today, units.to_kg(w_in))
            st.rerun()
    st.stop()

sex = settings["sex"]
age = calc.age_on(date.fromisoformat(settings["birthdate"]), today)
height = float(settings["height_cm"])
weight = comp.weight_kg
bf = comp.bf_pct
lean = comp.lean_kg
goal_bf = float(settings["goal_bf"])

# --- your numbers ----------------------------------------------------------- #
BMR_NAMES = {"cunningham": "Cunningham", "katch": "Katch–McArdle", "mifflin": "Mifflin–St Jeor"}
bmr_options = calc.bmr_options(sex, weight, height, age, lean)
chosen = calc.pick_bmr(bmr_options, settings["bmr_method"])
bmr = bmr_options[chosen]
act = calc.Activity(settings["neat"], settings["sessions_per_week"], settings["session_minutes"], settings["cardio_minutes_per_week"])
tdee_est = calc.tdee_estimate(bmr, weight, act)
obs = calc.observed_tdee(log, intake=food.complete_intake())

tdee, tdee_source = tdee_est, "estimated"
if obs is not None:
    source = st.session_state.get("tdee_source", "Observed")
    if source == "Observed":
        tdee, tdee_source = obs[0], "observed"
if settings["manual_tdee"]:
    tdee, tdee_source = float(settings["manual_tdee"]), "your number"

with st.container(horizontal=True, vertical_alignment="center"):
    st.caption(f"{sex.title()} · {age:.0f} y · {units.num(height / 2.54 if units.system == 'lb' else height, 0)} {'in' if units.system == 'lb' else 'cm'}")
    st.space("stretch")
    if st.button("Edit profile", icon=":material/edit:", type="tertiary"):
        ui.profile_dialog()

with st.grid(2):
    st.metric("Trend weight", f"{units.num(weight)} {units.label}", border=True, height="stretch")
    st.metric(
        "Body fat" + (" (est.)" if comp.estimated else ""), f"{bf:.1f}%" if bf is not None else "—", border=True, height="stretch",
        delta=(f"goal {goal_bf:g}%" if bf is not None else "add skinfolds on Body"), delta_color="off",
    )
    st.metric("Resting energy (BMR)", f"{bmr:,.0f} kcal", border=True, height="stretch", delta=BMR_NAMES[chosen], delta_color="off")
    st.metric("Maintenance (TDEE)", f"{tdee:,.0f} kcal", border=True, height="stretch", delta=tdee_source, delta_color="off")

if comp.estimated:
    st.caption(f":material/info: Body fat is estimated from your {comp.age_days}-day-old measurement ({comp.measured_bf_pct:.1f}%) and today's weight trend. Re-measure on the Body page to refresh it.")
if obs is not None:
    st.segmented_control("TDEE source", ["Observed", "Estimated"], default="Observed", required=True, key="tdee_source",
                         help=f"Observed = average calories logged ({obs[1]} days) minus what your weight trend says you stored or burned. Estimated = equation × activity ({tdee_est:,.0f} kcal).")
else:
    st.caption("Estimated from the equation × your activity. Log your food on the Food page (or calories on the Body page) for 10+ days and PlusOne will calibrate this to your real metabolism.")

# --- phase ------------------------------------------------------------------ #
st.markdown("#### Goal")
st.number_input(
    "Goal body fat (%)", 6.0, 40.0, goal_bf, step=0.5, format="%.1f", key="goal_bf_w",
    on_change=persist, args=("goal_bf", "goal_bf_w", float),
    help="You're cutting to this level first; the plan then moves to a lean bulk.",
)
if sex == "female" and goal_bf < 16:
    st.warning("Below ~16% is very lean for women and can affect hormones and health. Consider a higher goal or talk to a clinician.", icon=":material/warning:")
elif goal_bf < 8:
    st.warning("Sub-8% isn't sustainable for most people. Consider a higher goal.", icon=":material/warning:")

auto_phase = calc.auto_phase(bf, goal_bf)
if bf is None:
    auto_why = "Add a body-fat measurement and PlusOne will pick cut or bulk for you."
elif auto_phase == "cut":
    auto_why = f"You're at {bf:.1f}% and heading for {goal_bf:g}%."
else:
    auto_why = f"You're at or below your {goal_bf:g}% goal, so it's time to lean bulk."

phase_labels = {"auto": "Auto", **calc.PHASES}
phase_choice = st.segmented_control(
    "Phase", list(phase_labels), format_func=phase_labels.get, default=settings["phase"], required=True, key="phase_w",
    on_change=persist, args=("phase", "phase_w"),
)
phase = auto_phase if phase_choice == "auto" else phase_choice
if phase_choice == "auto":
    st.caption(f":material/auto_awesome: Auto picked **{calc.PHASES[auto_phase].lower()}**. {auto_why}")

pace_help = {
    "cut": "Rate of loss. Leaner means slower, to protect muscle (0.5–1% of bodyweight per week).",
    "bulk": "Surplus size: about 5%, 10% or 15% over maintenance.",
    "maintain": "Pace doesn't apply at maintenance.",
}
st.segmented_control(
    "Pace", list(calc.PACES), format_func=calc.PACES.get, default=settings["pace"], required=True, key="pace_w",
    on_change=persist, args=("pace", "pace_w"), help=pace_help[phase], disabled=phase == "maintain",
)

# --- macro split ------------------------------------------------------------ #
mode_labels = {"auto": "Evidence-based", "split": "Custom split", "manual": "My numbers"}
mode = st.segmented_control(
    "Macro split", list(mode_labels), format_func=mode_labels.get, default=settings["macro_mode"], required=True, key="mode_w",
    on_change=persist, args=("macro_mode", "mode_w"),
    help="Evidence-based sets protein from your body size (higher while cutting) and fat at the share below. "
    "Custom split lets you choose each macro as a % of calories; carbs get the rest. My numbers lets you type grams.",
)
protein_pct = None
if mode == "split":
    pc1, pc2 = st.columns(2)
    with pc1:
        st.slider(
            "Protein (% of calories)", 10, 40, int(settings["protein_pct"]), key="ppct_w",
            on_change=persist, args=("protein_pct", "ppct_w", float),
        )
    with pc2:
        st.slider(
            "Fat (% of calories)", 15, 40, int(settings["fat_pct"]), key="fpct_w",
            on_change=persist, args=("fat_pct", "fpct_w", float),
        )
    protein_pct = float(settings["protein_pct"])
    carb_share = 100 - protein_pct - float(settings["fat_pct"])
    st.caption(f"Carbs fill the rest: **{carb_share:g}%** of calories. Split: {protein_pct:g}% protein / {carb_share:g}% carbs / {float(settings['fat_pct']):g}% fat.")

manual = None
if mode == "manual":
    suggested = calc.plan_macros(phase, tdee, weight, bf, settings["pace"], float(settings["fat_pct"]), bmr)
    cols = st.columns(3, wrap=False)
    grams = []
    for col, (label, key, start) in zip(cols, (("Protein (g)", "manual_protein_g", suggested.protein_g), ("Carbs (g)", "manual_carb_g", suggested.carb_g), ("Fat (g)", "manual_fat_g", suggested.fat_g)), strict=True):
        with col:
            grams.append(st.number_input(label, 0, 1000, int(settings[key] or start), step=5, key=f"{key}_w", on_change=persist, args=(key, f"{key}_w", float)))
    manual = grams
    st.caption("Calories follow from these: protein and carbs are 4 kcal per gram, fat is 9. Phase and pace don't change your numbers.")

# --- targets ---------------------------------------------------------------- #
if manual:
    targets = calc.manual_targets(phase, tdee, weight, *manual)
else:
    targets = calc.plan_macros(phase, tdee, weight, bf, settings["pace"], float(settings["fat_pct"]), bmr, protein_pct)

with st.container(border=True):
    st.caption(f"{calc.PHASES[phase].upper()} · DAILY AVERAGE")
    st.metric(
        "Calories per day", f"{targets.kcal:,} kcal", delta_color="off",
        delta=f"{targets.adjustment_kcal:+,} vs maintenance" if targets.adjustment_kcal else "maintenance",
    )
    with st.grid(3):
        st.metric("Protein", f"{targets.protein_g} g", delta=f"{targets.protein_g / weight:.1f} g/kg · {targets.protein_g / weight / 2.2046:.2f} g/lb", delta_color="off")
        st.metric("Carbs", f"{targets.carb_g} g", delta=f"{targets.carb_g / weight:.1f} g/kg", delta_color="off")
        st.metric("Fat", f"{targets.fat_g} g", delta=f"{targets.fat_g / weight:.1f} g/kg", delta_color="off")
    weekly = targets.weekly_kcal
    st.caption(f"Weekly budget: **{weekly:,.0f} kcal** · protein {targets.protein_g * 7:,} g · carbs {targets.carb_g * 7:,} g · fat {targets.fat_g * 7:,} g")
    for note in targets.notes:
        st.caption(f":material/info: {note}")

if phase == "cut":
    rate_kg = abs(targets.rate_pct_week) / 100 * weight
    line = f"Expected loss: **{units.num(rate_kg, 2)} {units.label}/week** ({abs(targets.rate_pct_week):.2f}% of bodyweight)."
    if bf is not None:
        wks = calc.weeks_to_goal(weight, bf, goal_bf, abs(targets.rate_pct_week))
        if wks:
            target_w = calc.goal_weight(weight, bf, goal_bf)
            line += f" At that pace you'd reach ~{goal_bf:g}% (about {units.num(target_w)} {units.label}) in roughly **{wks:.0f} weeks**, around {(today + timedelta(weeks=wks)).strftime('%d %b %Y')}."
    st.markdown(line)
elif phase == "bulk":
    gain = targets.rate_pct_week / 100 * weight
    st.markdown(f"Expected gain: **~{units.num(gain, 2)} {units.label}/week** ({targets.rate_pct_week:.2f}% of bodyweight). The target is 0.25–0.5% per week.")
    if bf is not None and bf >= float(settings["bulk_ceiling"]):
        st.warning(f"You're at {bf:.1f}%, past the {settings['bulk_ceiling']:g}% bulk ceiling. Consider ending the bulk with a short cut.", icon=":material/flag:")

if bf is not None and bf <= goal_bf + 0.2 and phase == "cut":
    st.success(f"You're at {bf:.1f}%, at your goal. Hold maintenance for 1–2 weeks, then lean bulk.", icon=":material/emoji_events:", title="Goal reached")

# --- weekly check-in -------------------------------------------------------- #
st.markdown("#### Weekly check-in")
status, advice = calc.checkin(phase, targets.rate_pct_week, calc.weekly_rate_kg(log), weight)
if status == "ok":
    st.success(advice, icon=":material/check_circle:", title="On track")
elif status == "adjust":
    st.warning(advice, icon=":material/tune:", title="Adjust")
else:
    st.caption(advice)

# --- split + chart ---------------------------------------------------------- #
with st.expander("Day-by-day plan", icon=":material/calendar_view_week:", expanded=False):
    st.toggle(
        "Carb cycling (more on training days)", value=settings["carb_cycle"], key="cycle_w",
        on_change=persist, args=("carb_cycle", "cycle_w"),
        help="Same weekly calories, protein and fat; carbs shift towards the days you lift.",
    )
    train_days = int(settings["sessions_per_week"])
    if settings["carb_cycle"]:
        split = calc.day_split(targets, train_days)
        rows = [
            {"Day type": name, "Days / week": train_days if name == "Training day" else 7 - train_days,
             "Calories": v["kcal"], "Protein (g)": v["protein_g"], "Carbs (g)": v["carb_g"], "Fat (g)": v["fat_g"]}
            for name, v in split.items()
        ]
        st.table(pd.DataFrame(rows), hide_index=True, border="horizontal")
    else:
        st.caption("Every day is the same. Turn on carb cycling to shift carbs to training days without changing the weekly total.")

kcal_parts = {"Protein": targets.protein_g * 4, "Carbs": targets.carb_g * 4, "Fat": targets.fat_g * 9}
charts.donut(kcal_parts, alt="Share of daily calories from protein, carbohydrate and fat", key="macro_donut", center=f"{targets.kcal:,}")

# --- advanced --------------------------------------------------------------- #
with st.expander("Advanced", icon=":material/tune:"):
    if mode == "auto":
        st.number_input(
            "Fat share of calories (%)", 15.0, 40.0, float(settings["fat_pct"]), step=1.0, key="fat_pct_w",
            on_change=persist, args=("fat_pct", "fat_pct_w", float), help="15–30% is the researched range. Carbs fill what's left.",
        )
    bmr_labels = {"auto": "Auto (best available)", "cunningham": "Cunningham (needs body fat)", "katch": "Katch–McArdle (needs body fat)", "mifflin": "Mifflin–St Jeor"}
    st.number_input(
        "Your own maintenance calories (0 = calculate)", 0, 8000, int(settings["manual_tdee"]), step=50, key="mtdee_w",
        on_change=persist, args=("manual_tdee", "mtdee_w", float), help="Overrides the maintenance figure your targets are built from.",
    )
    st.selectbox("BMR equation", list(bmr_labels), index=list(bmr_labels).index(settings["bmr_method"]), format_func=bmr_labels.get, key="bmr_w", on_change=persist, args=("bmr_method", "bmr_w"))
    st.number_input("Bulk ceiling body fat (%)", 10.0, 30.0, float(settings["bulk_ceiling"]), step=0.5, key="ceil_w", on_change=persist, args=("bulk_ceiling", "ceil_w", float), help="A rule of thumb, not a study result: stop the bulk around here to keep the next cut short.")
    cmp = pd.DataFrame({"Equation": [bmr_labels[k].split(" (")[0] for k in bmr_options], "BMR (kcal)": [round(v) for v in bmr_options.values()]})
    st.table(cmp, hide_index=True, border="horizontal")
    st.caption("Prediction equations can be off by 10% or more for any one person. Calibrating with your own logged calories and weight beats any equation.")
