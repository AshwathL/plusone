from datetime import date, timedelta
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from plusone import store, training

APP = str(Path(__file__).resolve().parent.parent / "streamlit_app.py")
TODAY = date.today()


def ex(sets, rule="above", assisted=False, inc=2.5, n=3, lo=8, hi=12):
    return training.suggest_next(sets, n, lo, hi, inc, rule, assisted)


def test_zone():
    assert [training.zone(r, 8, 12) for r in (7, 8, 12, 13)] == ["below", "in", "in", "above"]


def test_weight_only_goes_up_after_beating_the_top_by_one_rep():
    # 8-12 range, rule "above": 12 on every set is not enough, 13 is
    twelve = ex([(60, 12), (60, 12), (60, 12)])
    assert (twelve.weight_kg, twelve.reps, twelve.increased) == (60, 13, False)
    assert "13 reps" in twelve.reason
    thirteen = ex([(60, 13), (60, 13), (60, 13)])
    assert (thirteen.weight_kg, thirteen.reps, thirteen.increased) == (62.5, 8, True)
    mixed = ex([(60, 13), (60, 13), (60, 12)])
    assert not mixed.increased and mixed.reps == 13  # one weak set holds it back


def test_top_rule_adds_weight_at_the_top():
    assert ex([(60, 12), (60, 12), (60, 12)], rule="top").increased
    assert ex([(60, 11), (60, 12), (60, 12)], rule="top").reps == 12


def test_reps_build_up_inside_the_range_and_drop_resets():
    assert ex([(60, 9), (60, 8), (60, 8)]).reps == 9  # beat the weakest set by one
    low = ex([(60, 6), (60, 8), (60, 8)])
    assert (low.weight_kg, low.reps) == (60, 8)
    assert "dipped under 8" in low.reason
    assert ex([(60, 12), (60, 12)]).reps == 13 and not ex([(60, 12), (60, 12)]).increased  # fewer sets than planned


def test_assisted_dips_count_down_assistance_to_bodyweight_and_beyond():
    step = ex([(-30, 13), (-30, 13), (-30, 13)], assisted=True, inc=5.0)
    assert step.weight_kg == -25 and step.increased and "assistance" in step.reason
    last = ex([(-5, 13), (-5, 13), (-5, 13)], assisted=True, inc=5.0)
    assert last.weight_kg == 0  # bodyweight dips
    weighted = ex([(0, 13), (0, 13), (0, 13)], assisted=True, inc=5.0)
    assert weighted.weight_kg == 5  # then weighted dips


def test_assisted_load_uses_bodyweight_so_progress_is_visible(tmp_db):
    store.save_body_entry(TODAY - timedelta(days=30), 80.0)
    store.save_body_entry(TODAY, 80.0)
    ids = store.apply_template("Full body (3 days)")
    dips = int(store.list_exercises().query("name == 'Assisted Dips (machine)'")["id"].iloc[0])
    assert store.list_exercises().set_index("id").loc[dips, "equipment"] == "Assisted"
    for offset, assist in ((14, -30.0), (7, -20.0)):
        wid = store.start_workout(ids[0], TODAY - timedelta(days=offset))
        we = store.add_workout_exercise(wid, dips, 3, 8, 12, 90)
        store.log_set(wid, we, dips, assist, 8, False)
        store.finish_workout(wid, "")
    frame = store.sets_frame()
    mine = frame[frame["exercise_id"] == dips].sort_values("day")
    assert mine["weight_kg"].tolist() == [-30, -20]
    assert mine["load_kg"].tolist() == pytest.approx([50, 60])  # 80 kg bodyweight minus the assistance
    change = training.strength_change(frame)
    assert change["pct"].iloc[0] == pytest.approx((60 - 50) / 50 * 100)


def test_train_screen_keeps_target_marks_zone_and_says_next_time(tmp_db):
    store.set_settings(progress_rule="above")
    rid = store.create_routine("Push")
    bench = int(store.list_exercises().query("name == 'Barbell Bench Press'")["id"].iloc[0])
    store.add_to_routine(rid, bench, 2, 8, 12, 60)
    old = store.start_workout(rid, TODAY - timedelta(days=3))
    we = int(store.workout_exercises(old)["id"].iloc[0])
    store.log_set(old, we, bench, 60.0, 12, False)
    store.log_set(old, we, bench, 60.0, 12, False)
    store.finish_workout(old, "")

    at = AppTest.from_file(APP, default_timeout=30).run()
    text = " ".join(m.value for m in at.markdown)
    assert "Barbell Bench Press" in text and "60 kg × 13+" in text  # the Up-next card already shows today's goal

    next(b for b in at.button if b.key == f"start_{rid}").click().run()
    assert not at.exception, [e.value for e in at.exception]
    wid = store.active_workout()["id"]
    card = " ".join(m.value for m in at.markdown)
    assert "Today: 60 kg × 13+" in card and "0/2 in zone" in card
    store.log_set(wid, int(store.workout_exercises(wid)["id"].iloc[0]), bench, 60.0, 13, False)
    store.log_set(wid, int(store.workout_exercises(wid)["id"].iloc[0]), bench, 60.0, 6, False)
    at.run()
    card = " ".join(m.value for m in at.markdown)
    assert "beat it" in card and "under" in card and "1/2 in zone" in card  # per-set zone marks; the 6-rep set doesn't count
    assert any("Next time: 60 kg × 8+" in i.value and "dipped under 8" in i.value for i in at.info)  # all sets in: verdict

    store.undo_last_set(int(store.workout_exercises(wid)["id"].iloc[0]))
    store.log_set(wid, int(store.workout_exercises(wid)["id"].iloc[0]), bench, 60.0, 13, False)
    at.run()
    assert any("Next time: 62.5 kg × 8+" in i.value for i in at.info)  # 13 on both sets: weight goes up


def test_never_suggests_fewer_reps_than_you_just_did():
    far_above = ex([(10, 25)])  # one set of 25 on an 8-12 exercise planned for 3 sets
    assert (far_above.weight_kg, far_above.reps, far_above.increased) == (10, 25, False)
    assert "all 3 sets" in far_above.reason
    assert ex([(10, 25), (10, 25), (10, 25)]).increased  # all three sets beat it: add weight
