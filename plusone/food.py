"""Food log, recipes, water and steps."""

from __future__ import annotations

from datetime import date, datetime

import pandas as pd

from plusone import calc, db, store

NUTRIENTS = ("kcal", "protein_g", "carb_g", "fat_g", "fibre_g", "chol_mg")
MEALS = ["Breakfast", "Lunch", "Snack", "Dinner"]


# --- foods ------------------------------------------------------------------ #
def list_foods() -> pd.DataFrame:
    return db.query("SELECT * FROM foods ORDER BY LOWER(name)")


def get_food(food_id: int) -> dict:
    found = db.query("SELECT * FROM foods WHERE id = :id", id=food_id)
    if found.empty:
        raise ValueError("That food no longer exists.")
    return found.to_dict("records")[0]


def _food_by_name(name: str) -> dict | None:
    found = db.query("SELECT * FROM foods WHERE LOWER(name) = :n", n=name.strip().lower())
    return None if found.empty else found.to_dict("records")[0]


def add_food(name: str, per100: dict[str, float], serving_name: str = "serving", serving_g: float = 100.0,
             source: str = "custom", category: str = "My foods") -> int:
    name = name.strip()
    if not name:
        raise ValueError("Give the food a name.")
    if _food_by_name(name):
        raise ValueError(f"'{name}' already exists. Pick a different name.")
    if serving_g <= 0:
        raise ValueError("Serving size must be more than 0 g.")
    values = {n: max(float(per100.get(n, 0.0)), 0.0) for n in NUTRIENTS}
    if values["protein_g"] + values["carb_g"] + values["fat_g"] > 101:
        raise ValueError("Protein + carbs + fat can't exceed 100 g per 100 g. Check the numbers and what they're per.")
    return db.insert_row(db.foods, name=name, category=category, serving_name=serving_name.strip() or "serving",
                         serving_g=float(serving_g), source=source, **values)


def delete_food(food_id: int) -> None:
    """Remove a food. Past log entries keep their numbers."""
    db.execute("DELETE FROM recipe_items WHERE recipe_id = :id", id=food_id)
    db.execute("DELETE FROM foods WHERE id = :id", id=food_id)


# --- recipes ---------------------------------------------------------------- #
def recipe_totals(items: list[tuple[str, float]]) -> dict[str, float]:
    """Total nutrients for (food name, grams) pairs."""
    totals = dict.fromkeys(NUTRIENTS, 0.0)
    for name, grams in items:
        food = _food_by_name(name)
        if food is None:
            raise ValueError(f"'{name}' is no longer in your foods.")
        for n in NUTRIENTS:
            totals[n] += food[n] * grams / 100
    return totals


def save_recipe(name: str, items: list[tuple[str, float]], cooked_g: float, servings: float) -> int:
    """Create or update a recipe. Values are stored per 100 g of the COOKED dish."""
    name = name.strip()
    if not name:
        raise ValueError("Give the recipe a name.")
    if not items:
        raise ValueError("Add at least one ingredient.")
    if cooked_g <= 0 or servings <= 0:
        raise ValueError("Cooked weight and servings must be more than 0.")
    existing = _food_by_name(name)
    if existing and existing["source"] != "recipe":
        raise ValueError(f"'{name}' is already a food. Give the recipe a different name.")
    totals = recipe_totals(items)
    values = {n: totals[n] * 100 / cooked_g for n in NUTRIENTS}
    fields = dict(name=name, category="Recipes", serving_name="serving", serving_g=cooked_g / servings, source="recipe", **values)
    with db.engine().begin() as conn:
        if existing:
            rid = int(existing["id"])
            conn.execute(db.foods.update().where(db.foods.c.id == rid).values(**fields))
            conn.execute(db.recipe_items.delete().where(db.recipe_items.c.recipe_id == rid))
        else:
            key = conn.execute(db.insert(db.foods).values(**fields)).inserted_primary_key
            assert key is not None
            rid = int(key[0])
        conn.execute(db.insert(db.recipe_items), [{"recipe_id": rid, "name": n, "grams": float(g)} for n, g in items])
    return rid


def recipe_ingredients(recipe_id: int) -> list[tuple[str, float]]:
    rows = db.query("SELECT name, grams FROM recipe_items WHERE recipe_id = :id ORDER BY id", id=recipe_id)
    return [(str(r["name"]), float(r["grams"])) for r in rows.to_dict("records")]


# --- log -------------------------------------------------------------------- #
def log_food(day: date, meal: str, food_id: int, grams: float) -> int:
    if grams <= 0:
        raise ValueError("Enter an amount above 0.")
    food = get_food(food_id)
    return db.insert_row(db.food_log, day=day.isoformat(), meal=meal, name=food["name"], grams=float(grams),
                         **{n: food[n] * grams / 100 for n in NUTRIENTS})


def day_entries(day: date) -> pd.DataFrame:
    return db.query("SELECT * FROM food_log WHERE day = :d ORDER BY id", d=day.isoformat())


def delete_entry(entry_id: int) -> None:
    db.execute("DELETE FROM food_log WHERE id = :id", id=entry_id)


def copy_day(source: date, target: date) -> int:
    rows = day_entries(source).to_dict("records")
    for r in rows:
        r.pop("id")
        r["day"] = target.isoformat()
    if rows:
        with db.engine().begin() as conn:
            conn.execute(db.insert(db.food_log), rows)
    return len(rows)


def daily_totals() -> pd.DataFrame:
    sums = ", ".join(f"SUM({n}) AS {n}" for n in NUTRIENTS)
    return db.query(f"SELECT day, {sums} FROM food_log GROUP BY day ORDER BY day")


# --- water, steps, day status ------------------------------------------------ #
def day_info(day: date) -> dict[str, int]:
    found = db.query("SELECT water_ml, steps, complete FROM day_log WHERE day = :d", d=day.isoformat())
    if found.empty:
        return {"water_ml": 0, "steps": 0, "complete": 0}
    return {k: int(v) for k, v in found.to_dict("records")[0].items()}


def set_day(day: date, **changes: int) -> None:
    current = day_info(day) | {k: int(v) for k, v in changes.items()}
    current["water_ml"] = max(current["water_ml"], 0)
    with db.engine().begin() as conn:
        conn.execute(db.day_log.delete().where(db.day_log.c.day == day.isoformat()))
        conn.execute(db.insert(db.day_log).values(day=day.isoformat(), **current))


def add_water(day: date, ml: int) -> None:
    set_day(day, water_ml=day_info(day)["water_ml"] + ml)


def complete_intake() -> pd.Series:
    """Calories eaten on days you marked as fully logged, indexed by date."""
    rows = db.query(
        "SELECT f.day, SUM(f.kcal) AS kcal FROM food_log f JOIN day_log d ON d.day = f.day "
        "WHERE d.complete = 1 GROUP BY f.day ORDER BY f.day"
    )
    return pd.Series(rows["kcal"].to_numpy(dtype=float), index=pd.to_datetime(rows["day"]), dtype=float)


# --- energy ----------------------------------------------------------------- #
def lifting_minutes(day: date) -> float:
    rows = db.query("SELECT started_at, finished_at FROM workouts WHERE day = :d AND finished_at IS NOT NULL", d=day.isoformat())
    total = 0.0
    for r in rows.to_dict("records"):
        span = datetime.fromisoformat(str(r["finished_at"])) - datetime.fromisoformat(str(r["started_at"]))
        total += min(max(span.total_seconds() / 60, 0), 150)  # a workout left open shouldn't count for hours
    return total


def current_numbers(today: date) -> dict | None:
    """Today's weight, BMR, maintenance and macro targets, or None until the profile and a weigh-in exist."""
    s = store.get_settings()
    log = store.body_frame()
    if not store.profile_complete(s):
        return None
    comp = calc.latest_composition(log, pd.Timestamp(today))
    if comp is None:
        return None
    age = calc.age_on(date.fromisoformat(str(s["birthdate"])), today)
    height = float(s["height_cm"])
    options = calc.bmr_options(str(s["sex"]), comp.weight_kg, height, age, comp.lean_kg)
    bmr = options[calc.pick_bmr(options, str(s["bmr_method"]))]
    observed = calc.observed_tdee(log, intake=complete_intake())
    activity = calc.Activity(str(s["neat"]), int(s["sessions_per_week"]), int(s["session_minutes"]), int(s["cardio_minutes_per_week"]))
    tdee = observed[0] if observed else calc.tdee_estimate(bmr, comp.weight_kg, activity)
    phase = str(s["phase"]) if s["phase"] != "auto" else calc.auto_phase(comp.bf_pct, float(s["goal_bf"]))
    split = float(s["protein_pct"]) if s["macro_mode"] == "split" else None
    targets = calc.plan_macros(phase, tdee, comp.weight_kg, comp.bf_pct, str(s["pace"]), float(s["fat_pct"]), bmr, split)
    return {"weight_kg": comp.weight_kg, "bf_pct": comp.bf_pct, "height_cm": height, "bmr": bmr, "tdee": tdee,
            "targets": targets, "goal_bf": float(s["goal_bf"])}
