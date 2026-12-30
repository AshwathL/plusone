from datetime import date
from pathlib import Path

from streamlit.testing.v1 import AppTest

from plusone import store, ui

APP = str(Path(__file__).resolve().parent.parent / "streamlit_app.py")


def test_body_and_gym_units_are_separate_settings(tmp_db):
    assert store.get_settings()["body_units"] == "kg"  # new default
    store.set_settings(units="lb", body_units="kg")
    s = store.get_settings()
    assert ui.get_units(s).system == "lb" and ui.get_body_units(s).system == "kg"
    assert round(ui.get_units(s).disp(45.359237), 1) == 100.0 and ui.get_body_units(s).disp(80.2) == 80.2


def test_a_backup_from_before_the_split_keeps_gym_lb_and_gives_body_kg(tmp_db):
    store.set_settings(units="lb")
    backup = store.export_tables()
    backup["settings"] = backup["settings"][backup["settings"]["key"] != "body_units"]  # an old backup has no such key
    store.import_tables(backup)
    s = store.get_settings()
    assert s["units"] == "lb" and s["body_units"] == "kg"


def test_pages_use_the_right_unit_for_what_they_show(tmp_db):
    store.set_settings(units="lb", body_units="kg", sex="male", birthdate="1995-01-01", height_cm=175.0)
    store.save_body_entry(date.today(), 80.2, 20.0, "manual")
    ids = store.apply_template("Full body (3 days)")
    wid = store.start_workout(ids[0], date.today())
    at = AppTest.from_file(APP, default_timeout=30).run()

    at.switch_page("app_pages/body.py").run()
    assert not at.exception, [e.value for e in at.exception]
    assert any(n.label == "Body weight (kg)" for n in at.number_input)
    assert not any("(lb)" in (n.label or "") for n in at.number_input)

    at.switch_page("app_pages/train.py").run()
    assert not at.exception, [e.value for e in at.exception]
    assert any("(lb)" in (n.label or "") for n in at.number_input)  # the weight you lift is in pounds
    assert wid


def test_settings_page_has_both_unit_controls(tmp_db):
    at = AppTest.from_file(APP, default_timeout=30).run()
    at.switch_page("app_pages/settings.py").run()
    assert not at.exception, [e.value for e in at.exception]
    at.segmented_control(key="body_units_w").set_value("lb").run()
    at.segmented_control(key="units_w").set_value("kg").run()
    assert store.get_settings()["body_units"] == "lb" and store.get_settings()["units"] == "kg"
