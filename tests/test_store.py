from datetime import date

import pytest

from plusone import seed, store


def test_seed_templates_reference_real_exercises(tmp_db):
    names = set(store.list_exercises()["name"])
    for tpl in seed.TEMPLATES.values():
        for rows in tpl["routines"].values():
            for ex, *_ in rows:
                assert ex in names, ex


def test_settings_roundtrip(tmp_db):
    s = store.get_settings()
    assert s["units"] == "kg" and s["carb_cycle"] is False and not store.profile_complete(s)
    store.set_settings(units="lb", goal_bf=14.5, carb_cycle=True, sex="male", birthdate="1995-01-01", height_cm=180.0)
    s = store.get_settings()
    assert s["units"] == "lb" and s["goal_bf"] == 14.5 and s["carb_cycle"] is True and store.profile_complete(s)


def test_routine_crud_and_ordering(tmp_db):
    a = store.create_routine("A")
    b = store.create_routine("B")
    assert list(store.list_routines()["name"]) == ["A", "B"]
    store.move_routine(b, -1)
    assert list(store.list_routines()["name"]) == ["B", "A"]
    ex = store.list_exercises()
    e1, e2, e3 = (int(i) for i in ex["id"].head(3))
    r1 = store.add_to_routine(a, e1)
    r2 = store.add_to_routine(a, e2)
    r3 = store.add_to_routine(a, e3)
    store.move_routine_exercise(r3, a, -1)
    assert list(store.routine_exercises(a)["id"]) == [r1, r3, r2]
    store.update_routine_exercise(r1, 5, 3, 5, 180)
    row = store.routine_exercises(a).set_index("id").loc[r1]
    assert (row.sets, row.rep_min, row.rep_max, row.rest_sec) == (5, 3, 5, 180)
    with pytest.raises(ValueError):
        store.update_routine_exercise(r1, 3, 10, 5, 60)
    copy = store.duplicate_routine(a)
    assert len(store.routine_exercises(copy)) == 3
    store.delete_routine(a)
    assert a not in list(store.list_routines()["id"])


def test_custom_exercise_rejects_duplicates(tmp_db):
    store.add_exercise("Zercher Squat", "Quads", "Barbell", 2.5)
    with pytest.raises(ValueError):
        store.add_exercise("zercher squat", "Quads", "Barbell", 2.5)


def test_full_workout_flow_and_progression(tmp_db):
    ids = store.apply_template("Full body (3 days)")
    rid = ids[0]
    wid = store.start_workout(rid, date(2025, 1, 6))
    assert store.active_workout()["id"] == wid
    wes = store.workout_exercises(wid)
    assert len(wes) == len(store.routine_exercises(rid))
    first = wes.iloc[0]
    for reps in (8, 8, 7):
        store.log_set(wid, int(first["id"]), int(first["exercise_id"]), 100.0, reps, False)
    store.log_set(wid, int(first["id"]), int(first["exercise_id"]), 60.0, 10, True)  # warm-up
    store.undo_last_set(int(first["id"]))  # undo the warm-up
    assert len(store.workout_sets(wid)) == 3
    store.finish_workout(wid, "felt good")
    assert store.active_workout() is None

    # second session: last-session lookup feeds progression
    wid2 = store.start_workout(rid, date(2025, 1, 8))
    last = store.last_sessions(wes["exercise_id"].astype(int).tolist(), wid2)
    assert last[int(first["exercise_id"])]["sets"] == [(100.0, 8), (100.0, 8), (100.0, 7)]
    we2 = store.workout_exercises(wid2).iloc[0]
    store.log_set(wid2, int(we2["id"]), int(we2["exercise_id"]), 100.0, 10, False)
    prs = store.workout_prs(wid2)
    assert prs and prs[0]["kind"] == "Est. 1RM"
    assert store.next_routine_id() == ids[1]  # after finishing the first routine, the next is up

    frame = store.sets_frame()
    assert len(frame) == 3  # only finished workouts by default
    store.discard_workout(wid2)
    assert store.active_workout() is None


def test_body_log_upsert(tmp_db):
    store.save_body_entry(date(2025, 1, 1), 85.0, calories=2500)
    store.save_body_entry(date(2025, 1, 1), 84.5, 18.2, "jp7", {"chest": 10})
    log = store.body_frame()
    assert len(log) == 1 and log["weight_kg"].iloc[0] == 84.5 and log["bf_pct"].iloc[0] == 18.2
    store.delete_body_entries([int(log["id"].iloc[0])])
    assert store.body_frame().empty


def test_library_has_requested_machines_and_sync_is_idempotent(tmp_db):
    from plusone import db, seed

    names = {n for n, *_ in seed.EXERCISES}
    for wanted in [
        "Underhand Lat Pulldown", "Lat Pulldown Machine Row", "Iso-Lateral Incline Chest Press",
        "Iso-Lateral Underhand Lat Pulldown", "Iso-Lateral Overhand Lat Pulldown", "Hack Squat Calf Raise",
        "Reverse Hack Squat", "Smith Machine Close-Grip Bench Press", "EZ-Bar Preacher Curl", "Arnold Press",
    ]:
        assert wanted in names, wanted
    assert len(names) == len(seed.EXERCISES)  # no duplicate names
    lib = store.list_exercises()
    assert set(lib["name"]) >= names
    assert db.sync_seed_exercises() == 0  # nothing new the second time
    assert {"Smith Machine"} <= set(lib["equipment"])


def test_sync_adds_new_builtins_without_touching_custom_or_history(tmp_db):
    from plusone import db

    db.execute("DELETE FROM exercises WHERE name = 'Smith Machine Squat'")
    mine = store.add_exercise("smith machine squat", "Quads", "Other", 5.0)  # same name as a built-in, different case
    db.execute("DELETE FROM exercises WHERE name = 'Arnold Press'")
    assert db.sync_seed_exercises() == 1  # Arnold Press restored; the clashing built-in is skipped
    lib = store.list_exercises()
    assert (lib["name"].str.lower() == "smith machine squat").sum() == 1
    assert int(lib.loc[lib["name"].str.lower() == "smith machine squat", "id"].iloc[0]) == mine

    # an old database that still has the previous name gets it renamed, not duplicated
    db.execute("UPDATE exercises SET name = 'Preacher Curl' WHERE name = 'Machine Preacher Curl'")
    assert db.sync_seed_exercises() == 0
    assert "Machine Preacher Curl" in set(store.list_exercises()["name"])


def test_routine_order_rotates_and_finished_goes_last(tmp_db):
    from datetime import date

    ids = store.apply_template("Upper / Lower (4 days)")
    assert store.routine_order() == ids and store.next_routine_id() == ids[0]
    wid = store.start_workout(ids[0], date(2025, 1, 6))
    store.finish_workout(wid, "")
    assert store.routine_order() == [ids[1], ids[2], ids[3], ids[0]]  # A just done -> bottom
    wid = store.start_workout(ids[2], date(2025, 1, 7))  # skipped ahead to C
    store.finish_workout(wid, "")
    assert store.routine_order() == [ids[3], ids[0], ids[1], ids[2]]
    wid = store.start_workout(ids[3], date(2025, 1, 8))
    store.discard_workout(wid)  # a discarded workout doesn't count
    assert store.next_routine_id() == ids[3]


def test_restore_from_real_csv_files(tmp_db):
    """CSV turns empty text into missing values; restore must still work (blank notes are the normal case)."""
    import io
    from datetime import date

    import pandas as pd

    ids = store.apply_template("Full body (3 days)")
    wid = store.start_workout(ids[0], date(2025, 1, 6))
    store.finish_workout(wid, "")
    store.save_body_entry(date(2025, 1, 6), 80.0)
    frames = {n: pd.read_csv(io.StringIO(f.to_csv(index=False))) for n, f in store.export_tables().items()}
    counts = store.import_tables(frames)
    assert counts["workouts"] == 1 and counts["body_log"] == 1
    assert store.recent_workouts(1)["notes"].iloc[0] == ""
