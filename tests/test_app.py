"""Headless UI smoke tests: drive every page through Streamlit's AppTest."""

from datetime import date, timedelta
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from plusone import store

APP = str(Path(__file__).resolve().parent.parent / "streamlit_app.py")


def new_app() -> AppTest:
    return AppTest.from_file(APP, default_timeout=30).run()


def goto(at: AppTest, page: str) -> AppTest:
    return at.switch_page(f"app_pages/{page}.py").run()


@pytest.mark.parametrize("page", ["train", "routines", "progress", "body", "plan", "settings", "evidence"])
def test_every_page_renders_empty(tmp_db, page):
    at = goto(new_app(), page)
    assert not at.exception, [e.value for e in at.exception]


def test_onboarding_to_first_workout(tmp_db):
    at = new_app()
    tpl = next(b for b in at.button if b.key and b.key.startswith("tpl_Upper"))
    tpl.click().run()
    assert not at.exception
    assert len(store.list_routines()) == 4

    start = next(b for b in at.button if b.key and b.key.startswith("start_"))
    start.click().run()
    assert not at.exception
    wk = store.active_workout()
    assert wk is not None

    # log two sets on the first exercise
    we = store.workout_exercises(int(wk["id"])).iloc[0]
    for reps in (8, 7):
        at.number_input(key=f"w_{we['id']}").set_value(80.0)
        at.number_input(key=f"r_{we['id']}").set_value(reps)
        at.button(key=f"FormSubmitter:form_{we['id']}-Log set").click().run()
        assert not at.exception, [e.value for e in at.exception]
    assert len(store.workout_sets(int(wk["id"]))) == 2

    next(b for b in at.button if b.label == "Finish workout").click().run()
    assert not at.exception, [e.value for e in at.exception]
    assert store.active_workout() is None
    assert at.session_state["summary"]["sets"] == 2


def _profile():
    store.set_settings(sex="male", birthdate="1995-01-01", height_cm=180.0)


def test_body_weight_only_entry_and_trends(tmp_db):
    _profile()
    at = goto(new_app(), "body")
    at.number_input(key="bl_weight").set_value(86.0).run()
    next(b for b in at.button if b.label == "Save entry").click().run()
    assert not at.exception, [e.value for e in at.exception]
    assert len(store.body_frame()) == 1
    at.segmented_control(key="body_view").set_value("Trends").run()
    assert not at.exception, [e.value for e in at.exception]
    at.segmented_control(key="body_view").set_value("Entries").run()
    assert not at.exception, [e.value for e in at.exception]


def test_body_skinfold_entry_computes_body_fat(tmp_db):
    _profile()
    at = goto(new_app(), "body")
    at.segmented_control(key="bl_mode").set_value("Skinfolds").run()
    at.selectbox(key="bl_method").select("jp3").run()
    for site in ("chest", "abdomen", "thigh"):
        at.number_input(key=f"sk_jp3_{site}").set_value(15.0)
    at.run()
    assert not at.exception, [e.value for e in at.exception]
    next(b for b in at.button if b.label == "Save entry").click().run()
    log = store.body_frame()
    assert len(log) == 1 and 8 < log["bf_pct"].iloc[0] < 25 and log["bf_method"].iloc[0] == "jp3"


def test_plan_page_with_data_gives_cut_targets(tmp_db):
    _profile()
    today = date.today()
    for i in range(21):
        d = today - timedelta(days=20 - i)
        store.save_body_entry(d, 88.0 - 0.07 * i, 20.0 if i == 20 else None, "manual" if i == 20 else None, None, 2500.0 if i % 2 == 0 else None)
    at = goto(new_app(), "plan")
    assert not at.exception, [e.value for e in at.exception]
    text = " ".join(m.value for m in at.metric)
    assert "Calories per day" in text or any(m.label == "Calories per day" for m in at.metric)
    cal = next(m for m in at.metric if m.label == "Calories per day")
    assert int(cal.value.replace(",", "").split()[0]) > 1500
    # switching phase and pace re-renders cleanly
    at.segmented_control(key="phase_w").set_value("bulk").run()
    assert not at.exception, [e.value for e in at.exception]
    at.segmented_control(key="pace_w").set_value("fast").run()
    assert not at.exception, [e.value for e in at.exception]


def test_progress_and_routines_with_history(tmp_db):
    ids = store.apply_template("Full body (3 days)")
    for k in range(3):
        wid = store.start_workout(ids[0], date.today() - timedelta(days=7 * (3 - k)))
        for we in store.workout_exercises(wid).itertuples():
            for r in (8, 8, 8):
                store.log_set(wid, int(we.id), int(we.exercise_id), 60.0 + 2.5 * k, r, False)
        store.finish_workout(wid)
    at = goto(new_app(), "progress")
    assert not at.exception, [e.value for e in at.exception]
    for view in ("Exercise", "History"):
        at.segmented_control(key="prog_view").set_value(view).run()
        assert not at.exception, [e.value for e in at.exception]
    at = goto(new_app(), "routines")
    assert not at.exception, [e.value for e in at.exception]


def test_picker_reuses_existing_and_creates_typed_exercises(tmp_db):
    import streamlit as st

    from plusone import picker, ui

    units = ui.Units("kg")
    st.session_state.clear()
    st.session_state["t_ex"] = "underhand lat pulldown"  # any casing finds the built-in
    lib_before = len(store.list_exercises())
    ex_id = picker.resolve("t", units)
    assert len(store.list_exercises()) == lib_before
    assert store.list_exercises().set_index("id").loc[ex_id, "name"] == "Underhand Lat Pulldown"

    st.session_state.update({"t_ex": "  Landmine Press ", "t_muscle": "Shoulders", "t_equip": "Barbell", "t_step": 2.5})
    new_id = picker.resolve("t", units)
    row = store.list_exercises().set_index("id").loc[new_id]
    assert (row["name"], row["muscle"], row["equipment"], row["is_custom"]) == ("Landmine Press", "Shoulders", "Barbell", 1)
    assert picker.resolve("t", units) == new_id  # typing it again reuses it

    picker.reset("t")
    assert not picker.is_ready("t")
    with pytest.raises(ValueError):
        picker.resolve("t", units)


def test_plan_custom_split_sliders_drive_macros(tmp_db):
    _profile()
    store.save_body_entry(date.today(), 80.0, 16.0, "manual", None, None)
    at = goto(new_app(), "plan")
    at.segmented_control(key="phase_w").set_value("maintain").run()
    at.segmented_control(key="mode_w").set_value("split").run()
    assert not at.exception, [e.value for e in at.exception]
    assert at.slider(key="ppct_w").value == 25 and at.slider(key="fpct_w").value == 25  # 25/25/50 by default
    kcal = int(next(m for m in at.metric if m.label == "Calories per day").value.replace(",", "").split()[0])
    grams = {m.label: int(m.value.split()[0]) for m in at.metric if m.label in ("Protein", "Carbs", "Fat")}
    assert abs(grams["Protein"] - kcal * 0.25 / 4) <= 1 and abs(grams["Carbs"] - kcal * 0.5 / 4) <= 1 and abs(grams["Fat"] - kcal * 0.25 / 9) <= 1
    at.slider(key="ppct_w").set_value(30).run()  # more protein -> fewer carbs
    assert not at.exception, [e.value for e in at.exception]
    assert int(next(m for m in at.metric if m.label == "Protein").value.split()[0]) > grams["Protein"]
    assert int(next(m for m in at.metric if m.label == "Carbs").value.split()[0]) < grams["Carbs"]
    assert store.get_settings()["protein_pct"] == 30.0 and store.get_settings()["macro_mode"] == "split"
