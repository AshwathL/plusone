"""Food log, recipes, water and steps."""

from __future__ import annotations

from datetime import date, datetime

import pandas as pd
from sqlalchemy.exc import IntegrityError

from plusone import calc, db, foods_seed, store

NUTRIENTS = ("kcal", "protein_g", "carb_g", "fat_g", "fibre_g", "chol_mg")
MEALS = ["Breakfast", "Lunch", "Snack", "Dinner"]


# --- foods ------------------------------------------------------------------ #
def portion(grams: float, food: dict | None) -> tuple[str, float]:
    """How an amount reads in pieces ("3 × egg") and how much one +/- tap should change it, in grams."""
    if not food:
        return "", 10.0
    unit = str(food["serving_name"]).removeprefix("1 ").strip()
    if not unit or unit == "serving" or unit[0].isdigit() or "/" in unit:  # no natural piece to count
        return "", 10.0
    size = float(food["serving_g"])
    return f"{round(grams / size, 2):g} × {unit}", size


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
    if len(name) > 120:
        raise ValueError("That name is too long (120 characters at most).")
    if _food_by_name(name):
        raise ValueError(f"'{name}' already exists. Pick a different name.")
    if serving_g <= 0:
        raise ValueError("Serving size must be more than 0 g.")
    values = {n: max(float(per100.get(n, 0.0)), 0.0) for n in NUTRIENTS}
    if values["protein_g"] + values["carb_g"] + values["fat_g"] > 101:
        raise ValueError("Protein + carbs + fat can't exceed 100 g per 100 g. Check the numbers and what they're per.")
    return db.insert_row(db.foods, name=name, category=category, serving_name=serving_name.strip()[:40] or "serving",
                         serving_g=float(serving_g), source=source, **values)


def _is_starter(name: str) -> bool:
    return any(row[0].lower() == name.lower() for row in [*foods_seed.FOODS, *foods_seed.RECIPES])


def delete_food(food_id: int) -> None:
    """Remove any food. Past log entries keep their numbers."""
    name = str(get_food(food_id)["name"])
    db.execute("DELETE FROM recipe_items WHERE recipe_id = :id", id=food_id)
    db.execute("DELETE FROM foods WHERE id = :id", id=food_id)
    if _is_starter(name):
        db.set_retired("retired_foods", name)


def rename_food(food_id: int, new_name: str) -> None:
    """Rename a food everywhere it appears: meal plan, recipes and past log entries."""
    new_name = new_name.strip()
    old = str(get_food(food_id)["name"])
    if not new_name:
        raise ValueError("Give the food a name.")
    if len(new_name) > 120:
        raise ValueError("That name is too long (120 characters at most).")
    if new_name == old:
        return
    other = _food_by_name(new_name)
    if other and other["id"] != food_id:
        raise ValueError(f"'{new_name}' already exists.")
    with db.engine().begin() as conn:
        conn.execute(db.foods.update().where(db.foods.c.id == food_id).values(name=new_name))
        conn.execute(db.plan_items.update().where(db.plan_items.c.food_name == old).values(food_name=new_name))
        conn.execute(db.recipe_items.update().where(db.recipe_items.c.name == old).values(name=new_name))
        conn.execute(db.food_log.update().where(db.food_log.c.name == old).values(name=new_name))
    if old.lower() != new_name.lower() and _is_starter(old):
        db.set_retired("retired_foods", old)


def move_entry(entry_id: int, meal: str, day: date) -> None:
    db.execute("UPDATE food_log SET meal = :m, day = :d WHERE id = :id", m=meal, d=day.isoformat(), id=entry_id)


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
    if len(name) > 120:
        raise ValueError("That name is too long (120 characters at most).")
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


def sync_starter_recipes() -> int:
    """Add the starter dishes that are missing (not ones you deleted or renamed). Returns how many were added."""
    with db.engine().begin() as conn:
        skip = db.retired(conn, "retired_foods")
    added = 0
    for name, items in foods_seed.RECIPES:
        if name.lower() in skip or _food_by_name(name):
            continue
        try:
            save_recipe(name, items, cooked_g=sum(g for _, g in items), servings=1)
            added += 1
        except ValueError:  # an ingredient was deleted or renamed; leave the dish out rather than guess
            continue
        except IntegrityError:  # another session added it a moment ago
            continue
    return added


def recipe_from_meal(day: date, meal: str, name: str) -> int:
    """Save what you logged for one meal as a single food you can pick next time."""
    entries = day_entries(day)
    entries = entries[entries["meal"] == meal]
    if entries.empty:
        raise ValueError("Nothing is logged for that meal yet.")
    items: dict[str, float] = {}
    for r in entries.to_dict("records"):
        items[str(r["name"])] = items.get(str(r["name"]), 0.0) + float(r["grams"])
    return save_recipe(name, list(items.items()), cooked_g=sum(items.values()), servings=1)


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


# --- meals and your meal plan ------------------------------------------------ #
MEAL_TEMPLATES = [{
    "name": "4 meals around an evening workout",
    "targets": {"manual_protein_g": 130.0, "manual_carb_g": 262.0, "manual_fat_g": 58.0},
    "meals": [
        ("Breakfast", "08:00", [("Egg (whole, boiled)", 150), ("Whole wheat bread", 56), ("Banana", 100)]),
        ("Lunch", "12:30", [("Chicken breast (raw)", 125), ("White rice (cooked)", 150), ("Curd / dahi (toned)", 100), ("Mixed vegetable sabzi", 150)]),
        ("Pre-workout", "16:30", [("Chicken breast (raw)", 125), ("White rice (cooked)", 150)]),
        ("Dinner", "20:00", [("Egg (whole, boiled)", 150), ("Plain dosa", 180), ("Milk (toned)", 250), ("Sambar", 150)]),
    ],
}, {
    "name": "Bread omelette, chicken pulav, egg dosa",
    "targets": None,
    "meals": [  # an amount of None means one serving of that dish
        ("Breakfast", "08:00", [("Bread omelette", None), ("Tea with milk (no sugar)", 100)]),
        ("Lunch", "13:15", [("Chicken pulav (one meal)", None)]),
        ("Pre-workout", "16:00", [("Chicken pulav (one meal)", None)]),
        ("Evening tea", "17:00", [("Tea with milk (no sugar)", 100)]),
        ("Dinner", "20:00", [("Egg dosa", None)]),
    ],
}]
MEAL_TEMPLATE = MEAL_TEMPLATES[0]


def list_slots() -> list[dict]:
    return db.query("SELECT * FROM meal_slots ORDER BY position, id").to_dict("records")


def _check_slot_name(name: str, slot_id: int | None = None) -> str:
    name = name.strip()[:20]
    if not name:
        raise ValueError("Give the meal a name.")
    if any(s["name"].lower() == name.lower() and s["id"] != slot_id for s in list_slots()):
        raise ValueError(f"You already have a meal called '{name}'.")
    return name


def add_slot(name: str, time: str = "") -> int:
    name = _check_slot_name(name)
    position = max((s["position"] for s in list_slots()), default=-1) + 1
    return db.insert_row(db.meal_slots, name=name, time=time, position=int(position))


def update_slot(slot_id: int, name: str, time: str) -> None:
    name = _check_slot_name(name, slot_id)
    old = db.query("SELECT name FROM meal_slots WHERE id = :id", id=slot_id)["name"].iloc[0]
    db.execute("UPDATE meal_slots SET name = :n, time = :t WHERE id = :id", n=name, t=time, id=slot_id)
    db.execute("UPDATE food_log SET meal = :n WHERE meal = :old", n=name, old=str(old))  # keep history under the new name


def delete_slot(slot_id: int) -> None:
    """Remove a meal from the plan. Food already logged under it stays in your history."""
    if len(list_slots()) <= 1:
        raise ValueError("Keep at least one meal.")
    db.execute("DELETE FROM plan_items WHERE slot_id = :id", id=slot_id)
    db.execute("DELETE FROM meal_slots WHERE id = :id", id=slot_id)


def move_slot(slot_id: int, delta: int) -> None:
    ids = [int(s["id"]) for s in list_slots()]
    i = ids.index(slot_id)
    j = i + delta
    if 0 <= j < len(ids):
        ids[i], ids[j] = ids[j], ids[i]
        for position, sid in enumerate(ids):
            db.execute("UPDATE meal_slots SET position = :p WHERE id = :id", p=position, id=sid)


def plan_items(slot_id: int) -> list[dict]:
    """Planned foods for a meal with their calories and macros at the planned weight."""
    items = db.query("SELECT * FROM plan_items WHERE slot_id = :id ORDER BY id", id=slot_id).to_dict("records")
    for item in items:
        food = _food_by_name(str(item["food_name"]))
        item["missing"] = food is None
        item["pieces"], item["step"] = portion(item["grams"], food)
        for n in NUTRIENTS:
            item[n] = food[n] * item["grams"] / 100 if food else 0.0
    return items


def plan_totals() -> dict[str, float]:
    items = [item for slot in list_slots() for item in plan_items(int(slot["id"]))]
    return {n: sum(i[n] for i in items) for n in NUTRIENTS}


def add_plan_item(slot_id: int, food_name: str, grams: float) -> int:
    if grams <= 0:
        raise ValueError("Enter an amount above 0.")
    return db.insert_row(db.plan_items, slot_id=slot_id, food_name=food_name, grams=float(grams))


def set_plan_grams(item_id: int, grams: float) -> None:
    db.execute("UPDATE plan_items SET grams = :g WHERE id = :id", g=float(grams), id=item_id)


def remove_plan_item(item_id: int) -> None:
    db.execute("DELETE FROM plan_items WHERE id = :id", id=item_id)


def log_slot(day: date, slot_id: int) -> int:
    """Log every planned food of one meal. Returns how many were added."""
    slot = next(s for s in list_slots() if s["id"] == slot_id)
    added = 0
    for item in plan_items(slot_id):
        if not item["missing"] and item["grams"] > 0:
            db.insert_row(db.food_log, day=day.isoformat(), meal=slot["name"], name=item["food_name"], grams=item["grams"],
                          **{n: item[n] for n in NUTRIENTS})
            added += 1
    return added


def save_logged_as_plan(day: date, slot_id: int) -> int:
    """Make what you actually ate for a meal the planned version of that meal."""
    slot = next(s for s in list_slots() if s["id"] == slot_id)
    entries = day_entries(day)
    rows = [{"slot_id": slot_id, "food_name": r["name"], "grams": float(r["grams"])}
            for r in entries[entries["meal"] == slot["name"]].to_dict("records")]
    if rows:
        with db.engine().begin() as conn:
            conn.execute(db.plan_items.delete().where(db.plan_items.c.slot_id == slot_id))
            conn.execute(db.insert(db.plan_items), rows)
    return len(rows)


def apply_meal_template(index: int = 0) -> None:
    """Replace the meal plan (not your food history) with a built-in plan, and its macro targets if it has them."""
    template = MEAL_TEMPLATES[index]
    needed = {f for _, _, items in template["meals"] for f, _ in items}
    for name in needed - set(list_foods()["name"]):  # renamed or deleted: bring the starter version back
        db.set_retired("retired_foods", name, False)
    db.sync_seed_foods()
    sync_starter_recipes()
    with db.engine().begin() as conn:
        conn.execute(db.plan_items.delete())
        conn.execute(db.meal_slots.delete())
        for position, (name, time, items) in enumerate(template["meals"]):
            key = conn.execute(db.insert(db.meal_slots).values(name=name, time=time, position=position)).inserted_primary_key
            assert key is not None
            rows = []
            for food_name, grams in items:
                found = _food_by_name(food_name)
                if found is None:
                    continue
                rows.append({"slot_id": int(key[0]), "food_name": found["name"], "grams": float(grams if grams is not None else found["serving_g"])})
            conn.execute(db.insert(db.plan_items), rows)
    if template["targets"]:
        store.set_settings(macro_mode="manual", **template["targets"])


# --- editing ----------------------------------------------------------------- #
def update_entry(entry_id: int, grams: float) -> None:
    """Change the amount of something already logged, scaling its numbers."""
    row = db.query("SELECT * FROM food_log WHERE id = :id", id=entry_id).to_dict("records")[0]
    if grams <= 0:
        raise ValueError("Enter an amount above 0, or delete the entry.")
    factor = grams / row["grams"]
    values = {n: row[n] * factor for n in NUTRIENTS}
    with db.engine().begin() as conn:
        conn.execute(db.food_log.update().where(db.food_log.c.id == entry_id).values(grams=float(grams), **values))


def update_food(food_id: int, per100: dict[str, float], serving_name: str, serving_g: float) -> None:
    """Correct any food's numbers. Past log entries are not rewritten."""
    values = {n: max(float(per100.get(n, 0.0)), 0.0) for n in NUTRIENTS}
    if values["protein_g"] + values["carb_g"] + values["fat_g"] > 101:
        raise ValueError("Protein + carbs + fat can't exceed 100 g per 100 g.")
    if serving_g <= 0:
        raise ValueError("Serving size must be more than 0 g.")
    source = "custom" if get_food(food_id)["source"] == "estimate" else get_food(food_id)["source"]
    with db.engine().begin() as conn:
        conn.execute(db.foods.update().where(db.foods.c.id == food_id).values(
            serving_name=serving_name.strip()[:40] or "serving", serving_g=float(serving_g), source=source, **values))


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
    tdee = float(s["manual_tdee"]) or (observed[0] if observed else calc.tdee_estimate(bmr, comp.weight_kg, activity))
    phase = str(s["phase"]) if s["phase"] != "auto" else calc.auto_phase(comp.bf_pct, float(s["goal_bf"]))
    split = float(s["protein_pct"]) if s["macro_mode"] == "split" else None
    if s["macro_mode"] == "manual" and s["manual_protein_g"]:
        targets = calc.manual_targets(phase, tdee, comp.weight_kg, float(s["manual_protein_g"]), float(s["manual_carb_g"]), float(s["manual_fat_g"]))
    else:
        targets = calc.plan_macros(phase, tdee, comp.weight_kg, comp.bf_pct, str(s["pace"]), float(s["fat_pct"]), bmr, split)
    return {"weight_kg": comp.weight_kg, "bf_pct": comp.bf_pct, "height_cm": height, "bmr": bmr, "tdee": tdee,
            "targets": targets, "goal_bf": float(s["goal_bf"])}
