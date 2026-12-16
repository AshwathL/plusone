from datetime import date, timedelta
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from plusone import db, food, store

APP = str(Path(__file__).resolve().parent.parent / "streamlit_app.py")
TODAY = date.today()


def fid(name: str) -> int:
    lib = food.list_foods()
    return int(lib.loc[lib["name"] == name, "id"].iloc[0])


def eid(name: str) -> int:
    lib = store.list_exercises()
    return int(lib.loc[lib["name"] == name, "id"].iloc[0])


def names(frame) -> set[str]:
    return set(frame["name"])


def ok(at: AppTest) -> None:
    assert not at.exception, [e.value for e in at.exception]


def page(name: str) -> AppTest:
    at = AppTest.from_file(APP, default_timeout=30).run()
    return at.switch_page(f"app_pages/{name}.py").run()


def test_renamed_food_follows_everywhere_and_stays_renamed(tmp_db):
    food.apply_meal_template()
    breakfast = food.list_slots()[0]["id"]
    food.log_slot(TODAY, breakfast)
    food.rename_food(fid("Banana"), "Yelakki banana")
    assert "Yelakki banana" in [i["food_name"] for i in food.plan_items(breakfast)]
    assert "Yelakki banana" in names(food.day_entries(TODAY))
    db.sync_seed_foods()  # a restart
    assert "Banana" not in names(food.list_foods())
    with pytest.raises(ValueError):
        food.rename_food(fid("Apple"), "yelakki banana")
    food.apply_meal_template()  # the ready-made plan still works: it brings the starter banana back
    assert not any(i["missing"] for i in food.plan_items(food.list_slots()[0]["id"]))


def test_deleted_food_stays_deleted(tmp_db):
    food.delete_food(fid("Gulab jamun"))
    db.sync_seed_foods()
    assert "Gulab jamun" not in names(food.list_foods())


def test_move_logged_item_to_another_meal_and_day(tmp_db):
    entry = food.log_food(TODAY, "Lunch", fid("Idli"), 90)
    food.move_entry(entry, "Dinner", TODAY - timedelta(days=1))
    assert food.day_entries(TODAY).empty
    assert food.day_entries(TODAY - timedelta(days=1))["meal"].tolist() == ["Dinner"]


def test_exercise_rename_delete_and_template_recovery(tmp_db):
    routine = store.apply_template("Full body (3 days)")[0]
    used = store.routine_exercises(routine).iloc[0]
    with pytest.raises(ValueError, match="routines"):
        store.delete_exercise(int(used["exercise_id"]))
    store.update_exercise(int(used["exercise_id"]), "My press", used["muscle"], used["equipment"], 5.0)
    assert store.routine_exercises(routine).iloc[0]["name"] == "My press"
    store.delete_exercise(eid("Arnold Press"))
    db.sync_seed_exercises()
    lib = names(store.list_exercises())
    assert used["name"] not in lib and "Arnold Press" not in lib
    store.apply_template("Full body (3 days)")  # needs the original name again
    assert used["name"] in names(store.list_exercises())


def test_screens_rename_move_and_override_maintenance(tmp_db):
    store.set_settings(sex="male", birthdate="1996-01-01", height_cm=175.0)
    store.save_body_entry(TODAY, 80.0, 18.0, "manual")
    entry = food.log_food(TODAY, "Lunch", fid("Idli"), 90)

    at = page("food")
    at.selectbox(key=f"mv_{entry}").set_value("Dinner").run()
    ok(at)
    assert food.day_entries(TODAY)["meal"].tolist() == ["Dinner"]
    at.segmented_control(key="food_view").set_value("foods").run()
    at.selectbox(key="edit_food").set_value("Idli").run()
    idli = fid("Idli")
    at.text_input(key=f"x_name_{idli}").set_value("Rava idli").run()
    at.button(key="x_save").click().run()
    ok(at)
    assert food.get_food(idli)["name"] == "Rava idli" and at.selectbox(key="edit_food").value == "Rava idli"
    at.button(key="x_delete").click().run()
    ok(at)
    assert "Rava idli" not in names(food.list_foods())

    at = page("routines")  # works even before any routine exists
    ex = eid("Arnold Press")
    at.selectbox(key="lib_pick").set_value(ex).run()
    at.text_input(key=f"lx_name_{ex}").set_value("Seated Arnold Press").run()
    at.button(key="lx_save").click().run()
    ok(at)
    assert "Seated Arnold Press" in names(store.list_exercises())
    at.button(key="lx_delete").click().run()
    ok(at)
    assert "Seated Arnold Press" not in names(store.list_exercises())

    at = page("plan")
    at.number_input(key="mtdee_w").set_value(2600).run()
    ok(at)
    assert food.current_numbers(TODAY)["tdee"] == 2600
    assert next(m for m in at.metric if m.label == "Maintenance (TDEE)").value.startswith("2,600")
