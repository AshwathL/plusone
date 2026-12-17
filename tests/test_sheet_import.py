import io
from pathlib import Path

import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

from plusone import sheet_import, store

APP = str(Path(__file__).resolve().parent.parent / "streamlit_app.py")


def workbook() -> dict[str, pd.DataFrame]:
    """A small sheet with the same quirks as the real one: notes inside weight cells, missing reps, assisted dips."""
    back = pd.DataFrame({
        "Date": pd.to_datetime(["2026-11-28 20:08:16", "2026-12-03 18:52:42"]),
        "bb curls": [20.0, "20 small bar"], "Reps": [10.0, 12.0],
        "hyp ext": [35.0, 35.0], "Reps.1": [None, None],
        "c.sp SA L.rows": ["105 per side", 115.0], "Reps.2": [15.0, 13.0],
    })
    legs = pd.DataFrame({
        "Date": pd.to_datetime(["2026-12-09 19:28:39"]), "Back squats ": ["Lp 230"], "Reps": [12.0],
        "Glute ext": ["Walk lunge 25db"], "Reps.1": ["Failure 2 sets"],
    })
    chest = pd.DataFrame({
        "Date": pd.to_datetime(["2026-11-26 18:27:54", "2026-12-10 18:50:57"]),
        "Ast. Dips": [116.0, 92.8], "Reps": [12.0, 11.0],
    })
    weight = pd.DataFrame({"Date": pd.to_datetime(["2026-11-12"]), "Weight ": [80.2], "Body fat %": [27.0]})
    return {"Back and biceps ": back, "Legs and abs": legs, "chest and triceps": chest, "Body weight": weight}


def test_parse_reads_quirky_cells():
    lifts = sheet_import.parse_lifts(workbook())
    by = lambda col, day: lifts[(lifts["Sheet column"] == col) & (lifts["Date"] == pd.Timestamp(day))].iloc[0]  # noqa: E731
    plain = by("bb curls", "2026-11-28")
    assert (plain["Exercise"], plain["Weight"], plain["Reps"], plain["Import"], plain["Routine"]) == ("Barbell Curl", 20, 10, True, "Back and biceps")
    noted = by("bb curls", "2026-12-03")
    assert noted["Weight"] == 20 and noted["Import"] and "small bar" in noted["Note"]
    assert not by("hyp ext", "2026-11-28")["Import"]  # no reps recorded
    leg_press = by("Back squats", "2026-12-09")
    assert (leg_press["Exercise"], leg_press["Weight"], leg_press["Reps"]) == ("Leg Press", 230, 12)  # "Lp 230" means leg press
    assert not by("Glute ext", "2026-12-09")["Import"]  # "Failure 2 sets" is not a rep count
    dips = by("Ast. Dips", "2026-12-10")
    assert (dips["Exercise"], dips["Weight"]) == ("Assisted Dips (machine)", -92.8)  # assistance is negative
    body = sheet_import.parse_body(workbook())
    assert body.iloc[0]["Weight"] == 80.2 and body.iloc[0]["Body fat %"] == 27
    assert sheet_import.guess_body_unit(body) == "kg"


def test_import_converts_creates_and_is_repeatable(tmp_db):
    sheets = workbook()
    lifts, body = sheet_import.parse_lifts(sheets), sheet_import.parse_body(sheets)
    first = store.import_history(lifts, body, "lb", "kg")
    assert first["workouts"] == 5 and first["weigh_ins"] == 1 and first["new_routines"] == 3
    assert first["new_exercises"] == 1  # the single-arm row isn't in the library; hyperextension has no reps so isn't imported
    frame = store.sets_frame()
    curl = frame[frame["name"] == "Barbell Curl"].sort_values("day")
    assert curl["weight_kg"].tolist() == pytest.approx([20 / 2.20462262185] * 2) and curl["reps"].tolist() == [10, 12]
    dips = frame[frame["name"] == "Assisted Dips (machine)"].sort_values("day")
    assert dips["weight_kg"].iloc[-1] == pytest.approx(-92.8 / 2.20462262185)
    assert store.body_frame().iloc[0]["weight_kg"] == 80.2 and store.body_frame().iloc[0]["bf_pct"] == 27
    assert store.recent_workouts(1)["day"].iloc[0] == "2026-12-10"
    again = store.import_history(lifts, body, "lb", "kg")
    assert again["workouts"] == 0 and again["skipped_workouts"] == 5  # nothing doubled
    assert len(store.sets_frame()) == len(frame)
    # the rotation now knows which routine you did last
    assert store.routine_order()[-1] == store.list_routines().query("name == 'chest and triceps'")["id"].iloc[0]


def test_body_import_replaces_the_entry_on_that_date(tmp_db):
    from datetime import date

    store.save_body_entry(date(2026, 11, 12), 99.0)
    store.import_history(pd.DataFrame(), sheet_import.parse_body(workbook()), "lb", "kg")
    log = store.body_frame()
    assert len(log) == 1 and log["weight_kg"].iloc[0] == 80.2


def test_only_google_sheet_links_are_fetched():
    for bad in ("https://example.com/x", "file:///c:/secret.xlsx", "http://docs.google.com/spreadsheets/d/" + "a" * 30, "docs.google.com"):
        with pytest.raises(ValueError, match="Google Sheets link"):
            sheet_import.fetch_google_sheet(bad)


def test_unreadable_files_are_rejected_cleanly():
    with pytest.raises(ValueError, match="read that file"):
        sheet_import.read_workbook(b"not a spreadsheet")


def test_settings_page_loads_an_uploaded_workbook_and_imports(tmp_db):
    buffer = io.BytesIO()
    with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
        for name, frame in workbook().items():
            frame.to_excel(writer, sheet_name=name.strip(), index=False)
    at = AppTest.from_file(APP, default_timeout=30).run()
    at.switch_page("app_pages/settings.py").run()
    assert not at.exception, [e.value for e in at.exception]

    # AppTest can't upload files, so load the preview the way the page does and let the page render and import it
    sheets = sheet_import.read_workbook(buffer.getvalue())
    at.session_state["imp_lifts"], at.session_state["imp_body"] = sheet_import.parse_lifts(sheets), sheet_import.parse_body(sheets)
    at.session_state["imp_body_unit"] = "kg"
    at.run()
    assert not at.exception, [e.value for e in at.exception]
    next(b for b in at.button if b.key == "imp_go").click().run()
    assert not at.exception, [e.value for e in at.exception]
    assert len(store.recent_workouts(10)) == 5 and len(store.body_frame()) == 1
    assert any("Imported 5 workouts" in s.value for s in at.success)


def test_assisted_sets_do_not_make_volume_negative(tmp_db):
    lifts = sheet_import.parse_lifts(workbook())
    store.import_history(lifts[lifts["Routine"] == "chest and triceps"], pd.DataFrame(), "lb", "kg")
    assert (store.recent_workouts(5)["volume"] >= 0).all()


def test_routines_made_by_import_get_rep_ranges_that_fit_your_reps(tmp_db):
    store.import_history(sheet_import.parse_lifts(workbook()), pd.DataFrame(), "lb", "kg")
    back = store.list_routines().query("name == 'Back and biceps'")["id"].iloc[0]
    ranges = {r.name: (r.rep_min, r.rep_max) for r in store.routine_exercises(int(back)).itertuples()}
    assert ranges["Barbell Curl"] == (8, 12) and ranges["Single-Arm Chest-Supported Row"] == (12, 15)
    assert store._rep_range(22) == (20, 25)


def test_columns_land_on_the_exercises_your_routines_already_use(tmp_db):
    """Your routine calls it 'chest supported upper back rows'; the sheet calls it 'Pro c.sp rows'."""
    mine = store.add_exercise("chest supported upper back rows", "Back", "Machine", 10)
    dips = store.add_exercise("bw dips / assisted dips", "Chest", "Other", 5)
    rid = store.create_routine("back and biceps")
    store.add_to_routine(rid, mine, 2, 8, 12, 90)
    cid = store.create_routine("chest and triceps")
    store.add_to_routine(cid, dips, 2, 8, 15, 90)
    sheets = workbook()
    sheets["Back and biceps "] = sheets["Back and biceps "].assign(**{"Pro c.sp rows": [90.0, 50.0], "Reps.3": [12.0, 15.0]})
    library, routines = store.import_context()
    lifts = sheet_import.parse_lifts(sheets, library, routines)
    assert lifts[lifts["Sheet column"] == "Pro c.sp rows"]["Exercise"].unique().tolist() == ["chest supported upper back rows"]
    assert lifts[lifts["Sheet column"] == "Ast. Dips"]["Exercise"].unique().tolist() == ["bw dips / assisted dips"]
    store.import_history(lifts, pd.DataFrame(), "lb", "kg")
    frame = store.sets_frame()
    assert set(frame[frame["name"] == "chest supported upper back rows"]["day"].dt.strftime("%Y-%m-%d")) == {"2026-11-28", "2026-12-03"}
    equipment = store.list_exercises().set_index("name")["equipment"]
    assert equipment["bw dips / assisted dips"] == "Assisted"  # so bodyweight is counted for the assistance


def test_redoing_an_import_replaces_the_earlier_one_but_not_your_own_workouts(tmp_db):
    from datetime import date

    own = store.start_workout(None, date(2026, 12, 16))
    lifts = sheet_import.parse_lifts(workbook())
    store.import_history(lifts, pd.DataFrame(), "lb", "kg")
    again = store.import_history(lifts, pd.DataFrame(), "lb", "kg", replace_earlier=True)
    assert again["replaced"] == 5 and again["workouts"] == 5 and again["skipped_workouts"] == 0
    from plusone import db

    ids = db.query("SELECT id FROM workouts")["id"].tolist()
    assert len(ids) == 6 and own in ids  # your own workout is still there


def test_you_can_point_a_sheet_column_at_any_exercise(tmp_db):
    mine = store.add_exercise("my odd name for rows", "Back", "Machine", 5)
    rid = store.create_routine("back and biceps")
    store.add_to_routine(rid, mine, 2, 8, 12, 90)
    lifts = sheet_import.parse_lifts(workbook())
    choices = sheet_import.column_choices(lifts)
    assert {"Routine", "Sheet column", "Exercise"} == set(choices.columns) and len(choices) == lifts[["Routine", "Sheet column"]].drop_duplicates().shape[0]
    mapped = sheet_import.apply_mapping(lifts, {("Back and biceps", "bb curls"): "my odd name for rows"})
    curls = mapped[(mapped["Routine"] == "Back and biceps") & (mapped["Sheet column"] == "bb curls")]
    assert set(curls["Exercise"]) == {"my odd name for rows"}
    assert mapped[mapped["Sheet column"] == "Back squats"]["Exercise"].tolist().count("Leg Press") == 1  # a cell that named leg press keeps it
    store.import_history(mapped, pd.DataFrame(), "lb", "kg")
    assert store.sets_frame().query("name == 'my odd name for rows'")["reps"].tolist() == [10, 12]


def test_settings_page_shows_a_dropdown_per_column_and_uses_your_choice(tmp_db):
    mine = store.add_exercise("my odd name for rows", "Back", "Machine", 5)
    sheets = workbook()
    at = AppTest.from_file(APP, default_timeout=30).run()
    at.switch_page("app_pages/settings.py").run()
    lifts = sheet_import.parse_lifts(sheets, *store.import_context())
    at.session_state["imp_lifts"], at.session_state["imp_body"] = lifts, sheet_import.parse_body(sheets)
    at.session_state["imp_body_unit"] = "kg"
    at.run()
    assert not at.exception, [e.value for e in at.exception]
    boxes = [s for s in at.selectbox if "bb curls" in s.label]
    assert len(boxes) == 1
    boxes[0].select("my odd name for rows").run()
    next(b for b in at.button if b.key == "imp_go").click().run()
    assert not at.exception, [e.value for e in at.exception]
    assert store.sets_frame().query("name == 'my odd name for rows'")["reps"].tolist() == [10, 12]
