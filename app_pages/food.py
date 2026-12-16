from datetime import date, timedelta

import pandas as pd
import streamlit as st

from plusone import calc, charts, food, store, ui

settings = store.get_settings()
units = ui.get_units(settings)
today = ui.today()
numbers = food.current_numbers(today)


def toast_error(e: Exception) -> None:
    st.toast(str(e), icon=":material/error:")


# --------------------------------------------------------------------------- #
# Log
# --------------------------------------------------------------------------- #
def add_entry(day: date) -> None:
    fid = st.session_state.get("log_food")
    if fid is None:
        return
    item = food.get_food(int(fid))
    amount = float(st.session_state.log_amount)
    grams = amount if st.session_state.log_unit == "grams" else amount * item["serving_g"]
    try:
        food.log_food(day, st.session_state.log_meal, int(fid), grams)
    except ValueError as e:
        toast_error(e)
        return
    st.session_state.log_food = None
    st.toast(f"Added {item['name']}.", icon=":material/check:")


def reset_amount() -> None:
    st.session_state.log_amount = 100.0 if st.session_state.get("log_unit") == "grams" else 1.0


def save_steps(day: date, key: str) -> None:
    food.set_day(day, steps=int(st.session_state[key]))


def save_complete(day: date, key: str) -> None:
    food.set_day(day, complete=int(st.session_state[key]))


def log_view() -> None:
    day = st.date_input("Day", today, max_value=today, key="food_day", format="DD/MM/YYYY")
    entries = food.day_entries(day)
    totals = {n: float(entries[n].sum()) for n in food.NUTRIENTS}
    targets = numbers["targets"] if numbers else None

    # --- totals ------------------------------------------------------------- #
    with st.container(border=True):
        if targets:
            left = targets.kcal - totals["kcal"]
            st.metric("Eaten", f"{totals['kcal']:,.0f} kcal", delta=f"{left:,.0f} left of {targets.kcal:,}" if left >= 0 else f"{-left:,.0f} over {targets.kcal:,}",
                      delta_color="off", delta_arrow="off")
            for label, key, goal in (("Protein", "protein_g", targets.protein_g), ("Carbs", "carb_g", targets.carb_g), ("Fat", "fat_g", targets.fat_g)):
                st.progress(min(totals[key] / goal, 1.0) if goal else 0.0, text=f"{label} {totals[key]:.0f} / {goal} g")
        else:
            st.metric("Eaten", f"{totals['kcal']:,.0f} kcal")
            st.caption(f"Protein {totals['protein_g']:.0f} g · carbs {totals['carb_g']:.0f} g · fat {totals['fat_g']:.0f} g. Set up your profile on the Plan page to see targets.")
        macro_kcal = totals["protein_g"] * 4 + totals["carb_g"] * 4 + totals["fat_g"] * 9
        line = f"Fibre {totals['fibre_g']:.0f} g · cholesterol {totals['chol_mg']:.0f} mg"
        if macro_kcal:
            line += (f" · split so far {totals['protein_g'] * 400 / macro_kcal:.0f}% protein / "
                     f"{totals['carb_g'] * 400 / macro_kcal:.0f}% carbs / {totals['fat_g'] * 900 / macro_kcal:.0f}% fat")
        st.caption(line)

    # --- add ---------------------------------------------------------------- #
    foods = food.list_foods().set_index("id")
    with st.container(border=True):
        st.markdown("**Add food**")
        fid = st.selectbox(
            "Food", foods.index.tolist(), index=None, key="log_food", placeholder="Search: roti, dal, paneer…",
            format_func=lambda i: foods.loc[i, "name"],
        )
        if fid is not None:
            item = foods.loc[fid]
            serving = f"{item['serving_name']} ({item['serving_g']:.0f} g)"
            st.caption(f"Per {serving}: {item['kcal'] * item['serving_g'] / 100:.0f} kcal · P {item['protein_g'] * item['serving_g'] / 100:.0f} g · "
                       f"C {item['carb_g'] * item['serving_g'] / 100:.0f} g · F {item['fat_g'] * item['serving_g'] / 100:.0f} g"
                       + (" · estimated values" if item["source"] == "estimate" else ""))
        st.segmented_control("Measure in", ["servings", "grams"], default="servings", required=True, key="log_unit", on_change=reset_amount)
        a, b = st.columns(2, wrap=False)
        a.number_input("Amount", 0.0, 5000.0, 1.0, step=0.5, key="log_amount")
        b.selectbox("Meal", food.MEALS, key="log_meal")
        st.button("Add", type="primary", icon=":material/add:", key="log_add", width="stretch", on_click=add_entry, args=(day,), disabled=fid is None)
        st.caption("Not listed? Add it under **My foods**, or build the dish under **Recipes**.")

    # --- what's logged ------------------------------------------------------ #
    if entries.empty:
        previous = day - timedelta(days=1)
        if not food.day_entries(previous).empty:
            st.button("Copy the previous day's food", icon=":material/content_copy:", key="copy_prev", width="stretch", on_click=food.copy_day, args=(previous, day))
    for meal in food.MEALS:
        rows = entries[entries["meal"] == meal]
        if rows.empty:
            continue
        st.markdown(f"**{meal}** · {rows['kcal'].sum():,.0f} kcal")
        for r in rows.to_dict("records"):
            with st.container(horizontal=True, vertical_alignment="center", wrap=False):
                st.markdown(f"{r['name']}  \n:gray[{r['grams']:.0f} g · {r['kcal']:.0f} kcal · P {r['protein_g']:.0f} · C {r['carb_g']:.0f} · F {r['fat_g']:.0f}]", width="stretch")
                st.button("", icon=":material/delete:", key=f"del_food_{r['id']}", type="tertiary", on_click=food.delete_entry, args=(int(r["id"]),))

    # --- water -------------------------------------------------------------- #
    info = food.day_info(day)
    water_goal = int(round(35 * numbers["weight_kg"] / 250) * 250) if numbers else 3000
    with st.container(border=True):
        st.markdown("**Water**")
        st.progress(min(info["water_ml"] / water_goal, 1.0), text=f"{info['water_ml'] / 1000:.2f} of {water_goal / 1000:.1f} L")
        with st.container(horizontal=True):
            st.button("+250 ml", key="water_250", on_click=food.add_water, args=(day, 250))
            st.button("+500 ml", key="water_500", on_click=food.add_water, args=(day, 500))
            st.button("Undo 250 ml", key="water_undo", type="tertiary", on_click=food.add_water, args=(day, -250))

    # --- steps and energy --------------------------------------------------- #
    with st.container(border=True):
        st.markdown("**Steps and calories burned**")
        steps_key = f"steps_{day.isoformat()}"
        st.number_input("Steps", 0, 100_000, info["steps"], step=500, key=steps_key, on_change=save_steps, args=(day, steps_key),
                        help="Type the day's total from your phone or watch.")
        if numbers:
            parts = calc.day_burn(numbers["bmr"], numbers["weight_kg"], numbers["height_cm"], info["steps"], food.lifting_minutes(day))
            burned = sum(parts.values())
            balance = totals["kcal"] - burned
            c, d = st.columns(2, wrap=False)
            c.metric("Burned (approx.)", f"{burned:,.0f} kcal")
            d.metric("Eaten − burned", f"{balance:+,.0f} kcal")
            st.caption(" · ".join(f"{name} {value:,.0f}" for name, value in parts.items() if value >= 1))
            if not info["steps"]:
                st.caption(":material/info: No steps entered, so walking isn't counted yet.")
        else:
            st.caption("Set up your profile and log a weight to see calories burned.")

    done_key = f"done_{day.isoformat()}"
    st.toggle("I've logged everything for this day", bool(info["complete"]), key=done_key, on_change=save_complete, args=(day, done_key),
              help="Only finished days count towards your weight projection and maintenance calibration, so a half-logged day can't skew them.")


# --------------------------------------------------------------------------- #
# Recipes
# --------------------------------------------------------------------------- #
def draft() -> list[tuple[str, float]]:
    return st.session_state.setdefault("recipe_draft", [])


def add_ingredient() -> None:
    name, grams = st.session_state.get("ing_food"), float(st.session_state.ing_grams)
    if name and grams > 0:
        draft().append((name, grams))
        st.session_state.ing_food = None


def remove_ingredient(index: int) -> None:
    draft().pop(index)


def load_recipe(ids: dict[str, int]) -> None:
    name = st.session_state.get("rec_load")
    if not name:
        st.session_state.recipe_draft = []
        st.session_state.rec_name = ""
        return
    item = food.get_food(ids[name])
    st.session_state.recipe_draft = food.recipe_ingredients(ids[name])
    st.session_state.rec_name = name
    total = sum(g for _, g in st.session_state.recipe_draft)
    cooked = total  # servings are recovered from the stored cooked weight
    try:
        totals = food.recipe_totals(st.session_state.recipe_draft)
        cooked = totals["kcal"] * 100 / item["kcal"] if item["kcal"] else total
    except ValueError as e:
        toast_error(e)
    st.session_state.rec_cooked = float(round(cooked))
    st.session_state.rec_servings = float(max(round(cooked / item["serving_g"], 1), 0.5))


def save_recipe() -> None:
    cooked = float(st.session_state.rec_cooked) or sum(g for _, g in draft())
    try:
        food.save_recipe(st.session_state.rec_name, draft(), cooked, float(st.session_state.rec_servings))
    except ValueError as e:
        toast_error(e)
        return
    st.toast(f"Saved {st.session_state.rec_name}. You can log it now.", icon=":material/check:")
    st.session_state.recipe_draft = []
    st.session_state.rec_name = ""
    st.session_state.rec_cooked = 0.0
    st.session_state.rec_load = None


def delete_recipe(recipe_id: int) -> None:
    food.delete_food(recipe_id)
    st.session_state.recipe_draft = []
    st.session_state.rec_name = ""
    st.session_state.rec_load = None


def recipes_view() -> None:
    foods = food.list_foods()
    recipes = {str(r["name"]): int(r["id"]) for r in foods[foods["source"] == "recipe"].to_dict("records")}
    if recipes:
        st.selectbox("Edit a saved recipe", list(recipes), index=None, key="rec_load", placeholder="Or start a new one below",
                     on_change=load_recipe, args=(recipes,))
    st.text_input("Recipe name", key="rec_name", placeholder="e.g. My chicken curry")
    with st.container(border=True):
        st.markdown("**Ingredients** (weigh them as they go in)")
        a, b = st.columns([2, 1], wrap=False, vertical_alignment="bottom")
        a.selectbox("Ingredient", foods[foods["source"] != "recipe"]["name"].tolist(), index=None, key="ing_food", placeholder="Search…")
        b.number_input("Grams", 0.0, 10000.0, 100.0, step=10.0, key="ing_grams")
        st.button("Add ingredient", icon=":material/add:", key="ing_add", on_click=add_ingredient)
        for i, (name, grams) in enumerate(draft()):
            with st.container(horizontal=True, vertical_alignment="center", wrap=False):
                st.markdown(f"{name} · {grams:g} g", width="stretch")
                st.button("", icon=":material/delete:", key=f"ing_rm_{i}", type="tertiary", on_click=remove_ingredient, args=(i,))
    raw = sum(g for _, g in draft())
    c, d = st.columns(2, wrap=False)
    c.number_input("Cooked weight (g)", 0.0, 50000.0, step=50.0, key="rec_cooked",
                   help="Weigh the finished dish. Leave at 0 to use the raw total. Water lost or added changes the values per 100 g.")
    d.number_input("Servings it makes", 0.5, 100.0, 1.0, step=0.5, key="rec_servings")
    if draft():
        try:
            totals = food.recipe_totals(draft())
        except ValueError as e:
            st.error(str(e), icon=":material/error:")
        else:
            n = float(st.session_state.rec_servings)
            cooked = float(st.session_state.rec_cooked) or raw
            st.caption(f"**Per serving ({cooked / n:.0f} g):** {totals['kcal'] / n:.0f} kcal · protein {totals['protein_g'] / n:.0f} g · carbs {totals['carb_g'] / n:.0f} g · "
                       f"fat {totals['fat_g'] / n:.0f} g · fibre {totals['fibre_g'] / n:.0f} g · cholesterol {totals['chol_mg'] / n:.0f} mg")
    st.button("Save recipe", type="primary", icon=":material/save:", key="rec_save", width="stretch", on_click=save_recipe, disabled=not draft())
    loaded = st.session_state.get("rec_load")
    if loaded in recipes:
        st.button("Delete this recipe", type="tertiary", icon=":material/delete:", key="rec_delete", on_click=delete_recipe, args=(recipes[loaded],))


# --------------------------------------------------------------------------- #
# My foods
# --------------------------------------------------------------------------- #
def add_custom() -> None:
    s = st.session_state
    serving_g = float(s.cf_serving_g)
    scale = 100 / serving_g if s.cf_per == "one serving" and serving_g > 0 else 1.0
    per100 = {n: float(s[f"cf_{n}"]) * scale for n in food.NUTRIENTS}
    try:
        food.add_food(s.cf_name, per100, s.cf_serving_name, serving_g)
    except ValueError as e:
        toast_error(e)
        return
    st.toast(f"Saved {s.cf_name}.", icon=":material/check:")
    s.cf_name = ""
    for n in food.NUTRIENTS:
        s[f"cf_{n}"] = 0.0


def my_foods_view() -> None:
    st.caption("Add something from a packet label, or copy numbers you trust from another app.")
    with st.container(border=True):
        st.text_input("Food name", key="cf_name", placeholder="e.g. Amul high protein paneer")
        a, b = st.columns(2, wrap=False)
        a.text_input("Serving is called", "serving", key="cf_serving_name")
        b.number_input("Serving weight (g)", 1.0, 2000.0, 100.0, step=5.0, key="cf_serving_g")
        st.segmented_control("The numbers below are per", ["100 g", "one serving"], default="100 g", required=True, key="cf_per")
        labels = {"kcal": "Calories", "protein_g": "Protein (g)", "carb_g": "Carbs (g)", "fat_g": "Fat (g)", "fibre_g": "Fibre (g)", "chol_mg": "Cholesterol (mg)"}
        cols = st.columns(2, wrap=False)
        for i, (n, label) in enumerate(labels.items()):
            cols[i % 2].number_input(label, 0.0, 5000.0, 0.0, step=1.0, key=f"cf_{n}")
        st.button("Save food", type="primary", icon=":material/save:", key="cf_save", width="stretch", on_click=add_custom)
    mine = food.list_foods()
    mine = mine[mine["source"] == "custom"]
    if not mine.empty:
        st.markdown("**Your foods** (values per 100 g)")
        for r in mine.to_dict("records"):
            with st.container(horizontal=True, vertical_alignment="center", wrap=False):
                st.markdown(f"{r['name']}  \n:gray[{r['kcal']:.0f} kcal · P {r['protein_g']:.0f} · C {r['carb_g']:.0f} · F {r['fat_g']:.0f}]", width="stretch")
                st.button("", icon=":material/delete:", key=f"del_cf_{r['id']}", type="tertiary", on_click=food.delete_food, args=(int(r["id"]),))


# --------------------------------------------------------------------------- #
# Trend
# --------------------------------------------------------------------------- #
def trend_view() -> None:
    if not numbers:
        st.info("Set up your profile and log a weight on the Plan page first.", icon=":material/info:")
        return
    intake = food.complete_intake()
    intake = intake[intake.index >= pd.Timestamp(today - timedelta(days=13))]
    rows = []
    for stamp, eaten in intake.items():
        day = stamp.date()
        steps = food.day_info(day)["steps"]
        burned = sum(calc.day_burn(numbers["bmr"], numbers["weight_kg"], numbers["height_cm"], steps, food.lifting_minutes(day)).values())
        rows.append({"day": stamp, "Eaten": round(float(eaten)), "Burned": round(burned)})
    if len(rows) < 3:
        st.info(f"Finish logging at least 3 days to see where your weight is heading ({len(rows)} so far). "
                "Turn on “I've logged everything” at the bottom of each day.", icon=":material/hourglass_top:")
        return
    frame = pd.DataFrame(rows)
    balances = (frame["Eaten"] - frame["Burned"]).tolist()
    weekly = calc.projected_weekly_change_kg(balances)
    assert weekly is not None
    weight = numbers["weight_kg"]

    with st.grid(2):
        st.metric("Average eaten", f"{frame['Eaten'].mean():,.0f} kcal", border=True)
        st.metric("Average burned", f"{frame['Burned'].mean():,.0f} kcal", border=True)
    st.metric("If you keep this up", f"{units.disp(weekly):+.2f} {units.label} per week", border=True)
    st.table(
        pd.DataFrame({"In": [f"{w} weeks" for w in (4, 8, 12)], f"Weight ({units.label})": [f"{units.disp(weight + weekly * w):.1f}" for w in (4, 8, 12)]}),
        hide_index=True, border="horizontal",
    )
    bf = numbers["bf_pct"]
    if bf is not None and weekly < 0 and bf > numbers["goal_bf"]:
        goal_w = calc.goal_weight(weight, bf, numbers["goal_bf"])
        weeks = (weight - goal_w) / -weekly
        st.caption(f"~{numbers['goal_bf']:g}% body fat at about {units.num(goal_w)} {units.label}: roughly **{weeks:.0f} weeks** at this rate.")
    charts.line_chart(frame, "day", [{"y": "Eaten", "name": "Eaten"}, {"y": "Burned", "name": "Burned"}], alt="Calories eaten and burned per finished day", key="food_trend")
    st.caption(f"Based on {len(rows)} finished days in the last 14. A rough guide: food values and calorie burn can each be off by 10% or more, "
               "the first week or two of a diet moves water as well as fat, and your weigh-ins are the real check.")


views = {"log": "Log", "recipes": "Recipes", "foods": "My foods", "trend": "Trend"}
view = st.segmented_control("View", list(views), format_func=views.get, default="log", required=True, key="food_view", label_visibility="collapsed")
{"log": log_view, "recipes": recipes_view, "foods": my_foods_view, "trend": trend_view}[view]()
