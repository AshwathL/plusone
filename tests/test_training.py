import pandas as pd
import pytest

from plusone import training


def test_epley():
    assert training.epley_1rm(100, 1) == 100
    assert training.epley_1rm(100, 10) == pytest.approx(133.33, abs=0.01)
    assert training.epley_1rm(0, 5) == 0


def test_suggest_adds_weight_when_all_sets_hit_top():
    s = training.suggest_next([(80, 12), (80, 12), (80, 12)], 3, 8, 12, 2.5)
    assert s and s.increased and s.weight_kg == 82.5 and s.reps == 8


def test_suggest_adds_rep_otherwise():
    s = training.suggest_next([(80, 10), (80, 9), (80, 8)], 3, 8, 12, 2.5)
    assert s and not s.increased and s.weight_kg == 80 and s.reps == 9


def test_suggest_missing_sets_does_not_increase():
    s = training.suggest_next([(80, 12), (80, 12)], 3, 8, 12, 2.5)
    assert s and not s.increased


def test_suggest_rebuilds_when_under_range():
    s = training.suggest_next([(80, 6), (80, 5)], 3, 8, 12, 2.5)
    assert s and s.weight_kg == 80 and s.reps == 8


def test_suggest_none_without_history():
    assert training.suggest_next([], 3, 8, 12, 2.5) is None


def test_detect_prs():
    prev = pd.DataFrame({"exercise_id": [1, 1, 2], "name": ["Bench"] * 2 + ["Row"], "weight_kg": [80, 82.5, 60], "reps": [8, 5, 10]})
    cur = pd.DataFrame({"exercise_id": [1, 2, 3], "name": ["Bench", "Row", "New"], "weight_kg": [85, 60, 40], "reps": [5, 10, 10]})
    prs = training.detect_prs(cur, prev)
    assert [(p["name"], p["kind"]) for p in prs] == [("Bench", "Heaviest set")]
    # same weight, more reps -> e1RM PR
    cur2 = pd.DataFrame({"exercise_id": [2], "name": ["Row"], "weight_kg": [60], "reps": [12]})
    assert training.detect_prs(cur2, prev)[0]["kind"] == "Est. 1RM"
