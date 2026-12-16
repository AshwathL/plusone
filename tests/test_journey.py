from datetime import date, timedelta
from pathlib import Path

import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

from plusone import calc, store, training

APP = str(Path(__file__).resolve().parent.parent / "streamlit_app.py")
TODAY = date.today()


def log(*rows) -> pd.DataFrame:
    return pd.DataFrame([{"day": pd.Timestamp(d), "weight_kg": w, "bf_pct": b} for d, w, b in rows])


def test_body_change_splits_weight_into_fat_and_lean():
    change = calc.body_change(log(("2026-01-01", 80, 20), ("2026-02-01", 78.5, None), ("2026-03-01", 76, 16)))
    assert change["weight_kg"] == -4 and change["bf_points"] == -4 and change["readings"] == 2
    assert change["fat_kg"] == pytest.approx(76 * 0.16 - 80 * 0.20)  # -3.84
    assert change["lean_kg"] == pytest.approx(76 * 0.84 - 80 * 0.80)  # -0.16
    assert "holding on to your lean mass" in calc.read_change(change)
    assert calc.body_change(log(("2026-01-01", 80, 20))) is None
    assert calc.body_change(log(("2026-01-01", 80, 20), ("2026-03-01", 76, 16)), pd.Timestamp("2026-02-01")) is None


@pytest.mark.parametrize(("fat", "lean", "words"), [
    (0.3, -0.4, "No clear change"), (-3.0, 1.5, "best case"), (-3.0, -2.0, "lean mass went with it"),
    (3.0, 1.5, "more fat than that"), (0.5, 2.0, "A good bulk"), (2.0, 0.1, "without a clear gain"), (0.2, -2.0, "Re-measure"),
])
def test_read_change_wording(fat, lean, words):
    assert words in calc.read_change({"fat_kg": fat, "lean_kg": lean})


def test_strength_change(tmp_db):
    ids = store.apply_template("Full body (3 days)")
    for offset, weight in ((14, 60.0), (7, 65.0)):
        wid = store.start_workout(ids[0], TODAY - timedelta(days=offset))
        we = store.workout_exercises(wid).iloc[0]
        store.log_set(wid, int(we["id"]), int(we["exercise_id"]), weight, 5, False)
        store.finish_workout(wid, "")
    result = training.strength_change(store.sets_frame())
    assert len(result) == 1 and result["pct"].iloc[0] == pytest.approx((65 - 60) / 60 * 100)
    assert training.strength_change(store.sets_frame(), pd.Timestamp(TODAY - timedelta(days=8))).empty


def test_tape_save_keeps_blank_sites_and_survives_backup(tmp_db):
    store.save_tape(TODAY, {"waist_cm": 84.0, "arm_cm": 0.0})
    store.save_tape(TODAY, {"arm_cm": 36.0, "waist_cm": 0.0})
    row = store.tape_frame().iloc[0]
    assert row["waist_cm"] == 84 and row["arm_cm"] == 36 and pd.isna(row["chest_cm"])
    backup = store.export_tables()
    store.import_tables(backup)
    assert len(store.tape_frame()) == 1


def test_body_page_saves_tape_and_shows_journey(tmp_db):
    store.set_settings(sex="male", birthdate="1996-01-01", height_cm=175.0)
    store.save_body_entry(TODAY - timedelta(days=60), 80.0, 20.0, "manual")
    at = AppTest.from_file(APP, default_timeout=30).run()
    at.switch_page("app_pages/body.py").run()
    at.number_input(key="bl_weight").set_value(76.0).run()
    at.segmented_control(key="bl_mode").set_value("Enter %").run()
    at.number_input(key="bl_bf_manual").set_value(16.0).run()
    at.number_input(key=f"tape_waist_cm_{TODAY.isoformat()}").set_value(82.0).run()
    next(b for b in at.button if b.label == "Save entry").click().run()
    assert not at.exception, [e.value for e in at.exception]
    assert store.tape_frame()["waist_cm"].iloc[0] == 82

    at.segmented_control(key="body_view").set_value("Trends").run()
    assert not at.exception, [e.value for e in at.exception]
    shown = {m.label: m.value for m in at.metric}
    assert shown["Weight"] == "-4.0 kg" and shown["Fat mass"] == "-3.8 kg" and shown["Lean mass"] == "-0.2 kg"
    at.segmented_control(key="journey_period").set_value("4 weeks").run()
    assert not at.exception and any("two different days" in i.value for i in at.info)
