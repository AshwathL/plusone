import io
from datetime import date, timedelta
from pathlib import Path

import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

from plusone import calc, food, foods_seed, store

APP = str(Path(__file__).resolve().parent.parent / "streamlit_app.py")
TODAY = date.today()


def fid(name: str) -> int:
    lib = food.list_foods()
    return int(lib.loc[lib["name"] == name, "id"].iloc[0])


def profile() -> None:
    store.set_settings(sex="male", birthdate="1996-01-01", height_cm=175.0)
    store.save_body_entry(TODAY, 80.0, 18.0, "manual")


def test_starter_foods_are_internally_consistent():
    names = [row[0].lower() for row in foods_seed.FOODS]
    assert len(names) == len(set(names))
    for name, _, kcal, p, c, f, fibre, chol, _, grams in foods_seed.FOODS:
        assert p + c + f <= 101 and fibre <= c + 1 and chol >= 0 and grams > 0, name
        if kcal > 40:  # calories should roughly agree with the macros
            assert abs(4 * p + 4 * c + 9 * f - kcal) / kcal < 0.25, name


def test_logging_snapshots_values_and_totals(tmp_db):
    food.log_food(TODAY, "Lunch", fid("Paneer"), 200)
    row = food.day_entries(TODAY).iloc[0]
    assert row["kcal"] == 580 and row["protein_g"] == 38
    food.delete_food(fid("Paneer"))
    assert food.day_entries(TODAY)["kcal"].sum() == 580  # history is kept
    with pytest.raises(ValueError):
        food.log_food(TODAY, "Lunch", fid("Ghee"), 0)


def test_recipe_uses_cooked_weight_and_servings(tmp_db):
    items = [("Chicken breast (raw)", 500.0), ("Cooking oil", 20.0)]
    rid = food.save_recipe("Dry chicken", items, cooked_g=400, servings=4)
    r = food.get_food(rid)
    assert r["serving_g"] == 100
    assert r["kcal"] == pytest.approx((500 * 1.10 + 20 * 9.0) * 100 / 400)
    assert r["protein_g"] == pytest.approx(500 * 0.23 * 100 / 400)
    assert food.save_recipe("Dry chicken", items[:1], 400, 2) == rid  # editing updates in place
    assert food.recipe_ingredients(rid) == [("Chicken breast (raw)", 500.0)]
    with pytest.raises(ValueError):
        food.save_recipe("Ghee", items, 400, 1)  # would overwrite a real food


def test_custom_food_rejects_impossible_label(tmp_db):
    with pytest.raises(ValueError, match="exceed 100 g"):
        food.add_food("Bad", {"kcal": 500, "protein_g": 60, "carb_g": 60})


def test_copy_day_water_steps_and_complete(tmp_db):
    yesterday = TODAY - timedelta(days=1)
    food.log_food(yesterday, "Breakfast", fid("Idli"), 135)
    assert food.copy_day(yesterday, TODAY) == 1 and len(food.day_entries(TODAY)) == 1
    food.add_water(TODAY, 500)
    food.add_water(TODAY, -750)
    assert food.day_info(TODAY)["water_ml"] == 0
    food.set_day(TODAY, steps=9000)
    food.add_water(TODAY, 250)
    assert food.day_info(TODAY) == {"water_ml": 250, "steps": 9000, "complete": 0}
    assert food.complete_intake().empty
    food.set_day(TODAY, complete=1)
    assert food.complete_intake().iloc[0] == pytest.approx(135 * 1.35)


def test_energy_and_projection_maths():
    assert calc.step_kcal(1500, 80, 175) == 0
    assert calc.step_kcal(10000, 80, 175) == pytest.approx(0.5 * 80 * 8000 * 0.415 * 1.75 / 1000)
    assert calc.projected_weekly_change_kg([]) is None
    assert calc.projected_weekly_change_kg([-550, -550]) == pytest.approx(-0.5)


def test_observed_tdee_uses_food_log_intake():
    days = [pd.Timestamp("2026-01-01") + pd.Timedelta(days=i) for i in range(21)]
    log = pd.DataFrame({"day": days, "weight_kg": [80.0] * 21, "calories": [None] * 21})
    intake = pd.Series([2400.0] * 14, index=days[-14:])
    assert calc.observed_tdee(log) is None
    result = calc.observed_tdee(log, intake=intake)
    assert result is not None and result[0] == pytest.approx(2400) and result[1] == 14


def test_backup_includes_food_and_old_backups_still_restore(tmp_db):
    food.log_food(TODAY, "Dinner", fid("Dal tadka"), 150)
    food.set_day(TODAY, water_ml=1000, steps=4000)
    frames = {n: pd.read_csv(io.StringIO(f.to_csv(index=False))) for n, f in store.export_tables().items()}
    food.delete_entry(int(food.day_entries(TODAY)["id"].iloc[0]))
    store.import_tables(frames)
    assert len(food.day_entries(TODAY)) == 1 and food.day_info(TODAY)["steps"] == 4000
    old = {n: frames[n] for n in store.CORE_TABLES}  # a backup from before food tracking
    store.import_tables(old)
    assert len(food.day_entries(TODAY)) == 1  # food data left alone


def test_food_page_log_water_steps_and_views(tmp_db):
    profile()
    at = AppTest.from_file(APP, default_timeout=30).run()
    at.switch_page("app_pages/food.py").run()
    assert not at.exception, [e.value for e in at.exception]

    at.selectbox(key="log_food").set_value(fid("Idli")).run()
    assert not at.exception, [e.value for e in at.exception]
    at.number_input(key="log_amount").set_value(3.0).run()
    at.button(key="log_add").click().run()
    assert not at.exception, [e.value for e in at.exception]
    assert food.day_entries(TODAY)["grams"].tolist() == [135.0]  # 3 idli x 45 g

    at.button(key="water_double").click().run()
    at.number_input(key=f"steps_{TODAY.isoformat()}").set_value(8000).run()
    at.toggle(key=f"done_{TODAY.isoformat()}").set_value(True).run()
    assert not at.exception, [e.value for e in at.exception]
    assert food.day_info(TODAY) == {"water_ml": 500, "steps": 8000, "complete": 1}
    assert any(m.label == "Burned (approx.)" for m in at.metric)

    for view in ("recipes", "foods", "trend"):
        at.segmented_control(key="food_view").set_value(view).run()
        assert not at.exception, (view, [e.value for e in at.exception])


def test_food_trend_projects_after_three_finished_days(tmp_db):
    profile()
    for i in range(4):
        d = TODAY - timedelta(days=i)
        food.log_food(d, "Lunch", fid("Chicken biryani"), 500)
        food.set_day(d, steps=6000, complete=1)
    at = AppTest.from_file(APP, default_timeout=30).run()
    at.switch_page("app_pages/food.py").run()
    at.segmented_control(key="food_view").set_value("trend").run()
    assert not at.exception, [e.value for e in at.exception]
    change = next(m for m in at.metric if m.label == "If you keep this up")
    assert change.value.startswith("-")  # 900 kcal a day is a big deficit


def test_recipe_builder_and_custom_food_ui(tmp_db):
    at = AppTest.from_file(APP, default_timeout=30).run()
    at.switch_page("app_pages/food.py").run()

    at.segmented_control(key="food_view").set_value("recipes").run()
    at.text_input(key="rec_name").set_value("Egg bhurji").run()
    at.selectbox(key="ing_food").set_value("Egg (whole, boiled)").run()
    at.number_input(key="ing_grams").set_value(150.0).run()
    at.button(key="ing_add").click().run()
    at.selectbox(key="ing_food").set_value("Cooking oil").run()
    at.number_input(key="ing_grams").set_value(10.0).run()
    at.button(key="ing_add").click().run()
    at.number_input(key="rec_cooked").set_value(150.0).run()
    at.number_input(key="rec_servings").set_value(2.0).run()
    at.button(key="rec_save").click().run()
    assert not at.exception, [e.value for e in at.exception]
    saved = food.get_food(fid("Egg bhurji"))
    assert saved["serving_g"] == 75 and saved["kcal"] == pytest.approx((150 * 1.5 + 10 * 9) * 100 / 150)

    at.selectbox(key="rec_load").set_value("Egg bhurji").run()  # reopen it for editing
    assert not at.exception, [e.value for e in at.exception]
    assert at.number_input(key="rec_cooked").value == 150 and at.number_input(key="rec_servings").value == 2
    assert at.text_input(key="rec_name").value == "Egg bhurji"

    at.segmented_control(key="food_view").set_value("foods").run()
    at.text_input(key="cf_name").set_value("Protein curd").run()
    at.number_input(key="cf_serving_g").set_value(200.0).run()
    at.segmented_control(key="cf_per").set_value("one serving").run()
    at.number_input(key="cf_kcal").set_value(160.0).run()
    at.number_input(key="cf_protein_g").set_value(20.0).run()
    at.button(key="cf_save").click().run()
    assert not at.exception, [e.value for e in at.exception]
    curd = food.get_food(fid("Protein curd"))
    assert curd["kcal"] == 80 and curd["protein_g"] == 10 and curd["source"] == "custom"


def _food_page() -> AppTest:
    at = AppTest.from_file(APP, default_timeout=30).run()
    return at.switch_page("app_pages/food.py").run()


def _ok(at: AppTest) -> None:
    assert not at.exception, [e.value for e in at.exception]


def test_meal_template_matches_stated_targets_roughly(tmp_db):
    food.apply_meal_template()
    assert [s["name"] for s in food.list_slots()] == ["Breakfast", "Lunch", "Pre-workout", "Dinner"]
    assert not any(i["missing"] for s in food.list_slots() for i in food.plan_items(s["id"]))
    totals = food.plan_totals()
    assert 2000 < totals["kcal"] < 2250 and 120 < totals["protein_g"] < 150
    assert store.get_settings()["macro_mode"] == "manual"


def test_manual_targets_add_up():
    t = calc.manual_targets("cut", 2500, 80.0, 130, 262, 58)
    assert t.kcal == 4 * 130 + 4 * 262 + 9 * 58 == 2090
    assert t.adjustment_kcal == -410 and t.rate_pct_week < 0


def test_meals_load_edit_log_and_change_amounts(tmp_db):
    profile()
    at = _food_page()
    at.segmented_control(key="food_view").set_value("meals").run()
    at.button(key="use_template_0").click().run()
    _ok(at)
    slots = food.list_slots()
    first = slots[0]["id"]
    assert at.text_input(key=f"sn_{first}").value == "Breakfast"  # not the stale default "Breakfast/Lunch/Snack" set
    assert at.text_input(key=f"sn_{slots[2]['id']}").value == "Pre-workout"

    at.text_input(key=f"sn_{first}").set_value("Meal 1").run()
    item = food.plan_items(first)[0]
    at.number_input(key=f"pi_{item['id']}").set_value(100.0).run()
    at.selectbox(key=f"pf_{first}").set_value("Apple").run()
    at.button(key=f"pa_{first}").click().run()
    _ok(at)
    assert [(i["food_name"], i["grams"]) for i in food.plan_items(first)][::3] == [("Egg (whole, boiled)", 100.0), ("Apple", 100.0)]
    at.button(key=f"dn_{first}").click().run()
    assert [s["name"] for s in food.list_slots()][:2] == ["Lunch", "Meal 1"]
    at.text_input(key="new_slot_name").set_value("Post-workout").run()
    at.button(key="new_slot").click().run()
    _ok(at)
    assert food.list_slots()[-1]["name"] == "Post-workout"

    at.segmented_control(key="food_view").set_value("log").run()
    at.button(key=f"log_slot_{first}").click().run()
    _ok(at)
    entries = food.day_entries(TODAY)
    assert len(entries) == 4 and set(entries["meal"]) == {"Meal 1"}
    egg = entries.iloc[0]
    at.number_input(key=f"eg_{egg['id']}").set_value(150.0).run()
    _ok(at)
    assert food.day_entries(TODAY).iloc[0]["kcal"] == pytest.approx(egg["kcal"] * 1.5)
    at.button(key=f"keep_{first}").click().run()
    assert food.plan_items(first)[0]["grams"] == 150
    at.button(key=f"del_food_{egg['id']}").click().run()
    _ok(at)
    assert len(food.day_entries(TODAY)) == 3


def test_goals_food_edit_and_custom_targets(tmp_db):
    profile()
    at = _food_page()
    at.segmented_control(key="food_view").set_value("meals").run()
    at.number_input(key="glass_ml_w").set_value(750).run()
    at.segmented_control(key="food_view").set_value("log").run()
    at.button(key="water_glass").click().run()
    assert food.day_info(TODAY)["water_ml"] == 750

    at.segmented_control(key="food_view").set_value("foods").run()
    at.selectbox(key="edit_food").set_value("Plain dosa").run()
    dosa = fid("Plain dosa")
    at.number_input(key=f"x_kcal_{dosa}").set_value(210.0).run()
    at.button(key="x_save").click().run()
    _ok(at)
    assert food.get_food(dosa)["kcal"] == 210 and food.get_food(dosa)["source"] == "custom"

    at.switch_page("app_pages/plan.py").run()
    at.segmented_control(key="mode_w").set_value("manual").run()
    at.number_input(key="manual_protein_g_w").set_value(140).run()
    at.number_input(key="manual_carb_g_w").set_value(250).run()
    at.number_input(key="manual_fat_g_w").set_value(60).run()
    _ok(at)
    assert next(m for m in at.metric if m.label == "Calories per day").value.startswith("2,100")
    assert food.current_numbers(TODAY)["targets"].protein_g == 140


def test_quantities_step_by_the_piece(tmp_db):
    egg = food.get_food(fid("Egg (whole, boiled)"))
    assert food.portion(150, egg) == ("3 × egg", 50)
    assert food.portion(180, food.get_food(fid("Plain dosa"))) == ("2 × dosa", 90)
    assert food.portion(125, food.get_food(fid("Chicken breast (raw)"))) == ("", 10.0)  # weighed, not counted
    assert food.portion(10, food.get_food(fid("Peanut butter")))[0] == "0.62 × tbsp"
    assert food.portion(50, None) == ("", 10.0)

    food.apply_meal_template()
    breakfast = food.list_slots()[0]["id"]
    at = _food_page()
    at.segmented_control(key="food_view").set_value("meals").run()
    eggs = food.plan_items(breakfast)[0]
    box = at.number_input(key=f"pi_{eggs['id']}")
    assert "3 × egg" in box.label and box.step == 50
    box.increment().run()
    _ok(at)
    assert food.plan_items(breakfast)[0]["grams"] == 200
    assert "4 × egg" in at.number_input(key=f"pi_{eggs['id']}").label


def test_starter_dishes_exist_and_follow_their_ingredients(tmp_db):
    assert food.sync_starter_recipes() == 3 and food.sync_starter_recipes() == 0  # added once (the app does this at startup)
    names_ = set(food.list_foods()["name"])
    assert {"Bread omelette", "Chicken pulav (one meal)", "Egg dosa"} <= names_
    pulav = food.get_food(fid("Chicken pulav (one meal)"))
    assert pulav["source"] == "recipe" and pulav["serving_g"] == 305  # 125 + 150 + 25 + 5 g
    assert pulav["kcal"] * 3.05 == pytest.approx(125 * 1.65 + 150 * 1.30 + 25 * 0.45 + 5 * 9.0)
    food.delete_food(fid("Egg dosa"))
    food.sync_starter_recipes()
    assert "Egg dosa" not in set(food.list_foods()["name"])  # stays deleted


def test_my_day_plan_uses_the_dishes(tmp_db):
    food.apply_meal_template(1)
    slots = food.list_slots()
    assert [s["name"] for s in slots] == ["Breakfast", "Lunch", "Pre-workout", "Evening tea", "Dinner"]
    assert not any(i["missing"] for s in slots for i in food.plan_items(s["id"]))
    lunch = food.plan_items(slots[1]["id"])[0]
    assert lunch["food_name"] == "Chicken pulav (one meal)" and lunch["grams"] == 305
    assert store.get_settings()["macro_mode"] == "auto"  # this plan doesn't touch your targets
    assert 1700 < food.plan_totals()["kcal"] < 2300


def test_save_a_logged_meal_as_one_food(tmp_db):
    food.log_food(TODAY, "Breakfast", fid("White bread"), 56)
    food.log_food(TODAY, "Breakfast", fid("Egg (whole, raw)"), 150)
    food.log_food(TODAY, "Breakfast", fid("Hershey's caramel syrup"), 15)
    rid = food.recipe_from_meal(TODAY, "Breakfast", "My bread omelette")
    saved = food.get_food(rid)
    assert saved["serving_g"] == pytest.approx(221) and saved["source"] == "recipe"
    assert saved["kcal"] * 2.21 == pytest.approx(56 * 2.65 + 150 * 1.43 + 15 * 2.55)
    with pytest.raises(ValueError, match="Nothing is logged"):
        food.recipe_from_meal(TODAY, "Dinner", "Empty")


def test_save_meal_as_food_from_the_log_screen(tmp_db):
    food.log_food(TODAY, "Breakfast", fid("Idli"), 90)
    at = AppTest.from_file(APP, default_timeout=30).run()
    at.switch_page("app_pages/food.py").run()
    at.text_input(key="asfood_Breakfast").set_value("Two idli").run()
    at.button(key="asfood_btn_Breakfast").click().run()
    assert not at.exception, [e.value for e in at.exception]
    assert food.get_food(fid("Two idli"))["serving_g"] == 90


def test_starter_recipes_survive_two_sessions_adding_them_at_once(tmp_db, monkeypatch):
    food.sync_starter_recipes()
    before = len(food.list_foods())
    real = food._food_by_name
    monkeypatch.setattr(food, "_food_by_name", lambda name: None)  # the other session hadn't finished when this one looked
    assert food.sync_starter_recipes() == 0  # the duplicate is skipped, not raised
    monkeypatch.setattr(food, "_food_by_name", real)
    assert len(food.list_foods()) == before
