from datetime import date

import pandas as pd
import pytest

from plusone import calc


def test_siri_known_value():
    assert calc.siri(1.05) == pytest.approx(21.43, abs=0.01)


def test_jp7_male_hand_computed():
    # S=100, age 30: 1.112 - 0.043499 + 0.0055 - 0.0086478 = 1.0653532
    sites = dict.fromkeys(calc.method_sites("jp7", "male"), 100 / 7)
    density = calc.body_density("jp7", "male", 30, sites)
    assert density == pytest.approx(1.0653532, abs=1e-5)
    assert calc.body_fat_pct("jp7", "male", 30, sites) == pytest.approx(14.7, abs=0.1)


def test_jp7_female_hand_computed():
    # S=120, age 30: 1.097 - 0.05636 + 0.00806 - 0.00385 = 1.04485 -> ~23.7%
    sites = dict.fromkeys(calc.method_sites("jp7", "female"), 120 / 7)
    assert calc.body_fat_pct("jp7", "female", 30, sites) == pytest.approx(23.7, abs=0.15)


def test_jp3_uses_sex_specific_sites():
    assert calc.method_sites("jp3", "male") == ["chest", "abdomen", "thigh"]
    assert calc.method_sites("jp3", "female") == ["triceps", "suprailiac", "thigh"]
    sites = {"chest": 10, "abdomen": 20, "thigh": 15}
    # S=45, age 30: 1.10938 - 0.0372015 + 0.00324 - 0.007722 = 1.0677 -> 13.6%
    assert calc.body_fat_pct("jp3", "male", 30, sites) == pytest.approx(13.6, abs=0.1)


def test_dw4_age_bands_and_plausible_range():
    sites = {"biceps": 6, "triceps": 10, "subscapular": 14, "suprailiac": 16}  # sum 46
    young = calc.body_fat_pct("dw4", "male", 25, sites)
    older = calc.body_fat_pct("dw4", "male", 45, sites)
    assert 10 < young < 25
    assert older != young


def test_missing_site_raises():
    with pytest.raises(ValueError, match="Missing"):
        calc.body_density("jp7", "male", 30, {"chest": 10})


def test_more_skinfold_means_more_fat():
    low = calc.body_fat_pct("jp7", "male", 30, dict.fromkeys(calc.method_sites("jp7", "male"), 8))
    high = calc.body_fat_pct("jp7", "male", 30, dict.fromkeys(calc.method_sites("jp7", "male"), 20))
    assert high > low + 8


def test_bmr_equations():
    assert calc.bmr_mifflin("male", 80, 180, 30) == pytest.approx(1780, abs=1)
    assert calc.bmr_mifflin("female", 60, 165, 30) == pytest.approx(1320.25, abs=1)
    assert calc.bmr_katch_mcardle(70) == pytest.approx(1882)
    assert calc.bmr_cunningham(70) == pytest.approx(2040)


def test_age_on():
    assert calc.age_on(date(1995, 6, 1), date(2025, 6, 1)) == pytest.approx(30, abs=0.01)


def test_goal_weight_holds_lean_mass():
    # 80 kg at 20% => 64 kg lean => 75.29 kg at 15%
    assert calc.goal_weight(80, 20, 15) == pytest.approx(75.29, abs=0.01)


def test_cut_rate_cap_is_slower_when_leaner():
    assert calc.cut_rate_cap(25) == 1.0
    assert calc.cut_rate_cap(12) == 0.5
    assert calc.cut_rate_cap(16) == pytest.approx(0.75)
    assert calc.cut_rate_cap(10) == 0.5


def test_protein_per_kg_lbm_in_helms_range():
    assert calc.protein_per_kg_lbm(30) == pytest.approx(2.3)
    assert calc.protein_per_kg_lbm(8) == pytest.approx(3.1)
    assert 2.3 < calc.protein_per_kg_lbm(18) < 3.1


def _targets(phase="cut", pace="standard", bf=20.0, weight=85.0, tdee=2900.0):
    return calc.plan_macros(phase, tdee, weight, bf, pace, 25.0, bmr=1900)


def test_cut_targets_are_consistent():
    t = _targets()
    assert t.kcal < t.tdee
    assert 0.5 <= abs(t.rate_pct_week) <= 1.0
    kcal_from_macros = t.protein_g * 4 + t.carb_g * 4 + t.fat_g * 9
    assert kcal_from_macros == pytest.approx(t.kcal, abs=15)
    lbm = calc.lean_mass(85, 20)
    assert t.protein_g >= 2.3 * lbm - 1
    assert t.protein_g >= 2.0 * 85 - 1


def test_cut_gentle_slower_than_fast():
    assert _targets(pace="gentle").kcal > _targets(pace="fast").kcal


def test_cut_deficit_never_exceeds_25_percent_or_bmr():
    t = calc.plan_macros("cut", 2000, 100, 30, "fast", 25.0, bmr=1900)
    assert t.kcal >= 1900
    t2 = calc.plan_macros("cut", 3000, 100, 30, "fast", 25.0, bmr=1200)
    assert t2.kcal >= 0.75 * 3000 - 1


def test_bulk_and_maintain():
    bulk = _targets("bulk", "standard")
    assert bulk.kcal == pytest.approx(2900 * 1.10, abs=1)
    assert 0.2 < bulk.rate_pct_week < 0.6
    maint = _targets("maintain")
    assert maint.kcal == 2900 and maint.adjustment_kcal == 0


def test_day_split_preserves_weekly_calories():
    t = _targets()
    split = calc.day_split(t, 4)
    weekly = split["Training day"]["kcal"] * 4 + split["Rest day"]["kcal"] * 3
    assert weekly == pytest.approx(t.kcal * 7, abs=5)
    assert split["Training day"]["kcal"] > split["Rest day"]["kcal"]
    assert split["Training day"]["protein_g"] == split["Rest day"]["protein_g"]


def test_weeks_to_goal():
    wks = calc.weeks_to_goal(85, 20, 15, 0.75)
    assert wks == pytest.approx((85 - calc.goal_weight(85, 20, 15)) / (0.0075 * 85))
    assert calc.weeks_to_goal(85, 14, 15, 0.75) is None


def _log(days=28, start=85.0, per_day=-0.08, calories=None):
    d = pd.DataFrame({"day": pd.date_range("2025-01-01", periods=days), "weight_kg": [start + per_day * i for i in range(days)]})
    d["calories"] = calories
    d["bf_pct"] = None
    return d


def test_weekly_rate_and_trend():
    log = _log()
    assert calc.weekly_rate_kg(log) == pytest.approx(-0.56, abs=0.01)
    trend = calc.trend_weights(log)
    assert trend.iloc[-1] > log["weight_kg"].iloc[-1]  # smoothed value lags a falling series
    assert calc.weekly_rate_kg(log.head(3)) is None


def test_observed_tdee_recovers_known_expenditure():
    # eating 2400, losing 0.08 kg/day => TDEE = 2400 + 0.08*7700 = 3016
    log = _log(calories=2400.0)
    kcal, n = calc.observed_tdee(log)
    assert kcal == pytest.approx(3016, abs=5)
    assert n >= 10
    assert calc.observed_tdee(_log()) is None  # no calories logged


def test_checkin_messages():
    assert calc.checkin("cut", -0.75, None, 85)[0] == "wait"
    assert calc.checkin("cut", -0.75, -0.64, 85)[0] == "ok"  # -0.75%/wk
    assert calc.checkin("cut", -0.75, -0.1, 85)[0] == "adjust"  # too slow
    assert calc.checkin("cut", -0.75, -1.2, 85)[0] == "adjust"  # too fast
    assert calc.checkin("bulk", 0.3, 0.3, 85)[0] == "ok"
    assert calc.checkin("bulk", 0.3, 0.0, 85)[0] == "adjust"


def test_latest_composition_estimates_when_stale():
    log = pd.DataFrame(
        {
            "day": pd.to_datetime(["2025-01-01", "2025-02-01"]),
            "weight_kg": [90.0, 85.0],
            "bf_pct": [20.0, None],
        }
    )
    comp = calc.latest_composition(log, pd.Timestamp("2025-02-01"))
    assert comp is not None and comp.estimated and comp.age_days == 31
    assert comp.bf_pct < 20  # lean mass held, fat lost
    assert comp.lean_kg == pytest.approx(72, abs=0.5)


def test_custom_split_25_25_50_at_maintenance():
    t = calc.plan_macros("maintain", 2600, 80.0, 16.0, protein_pct=25, fat_pct=25)
    assert t.kcal == 2600
    assert t.protein_g == 162 or t.protein_g == 163  # 2600 * 25% / 4 = 162.5
    assert abs(t.fat_g - 72) <= 1  # 2600 * 25% / 9
    assert abs(t.carb_g - 325) <= 1  # 2600 * 50% / 4
    assert abs(t.protein_g * 4 + t.carb_g * 4 + t.fat_g * 9 - 2600) <= 10
    assert not t.notes  # 2.0 g/kg protein, 0.9 g/kg fat: nothing to warn about


def test_custom_split_warns_when_protein_low_or_fat_low():
    low = calc.plan_macros("maintain", 2000, 90.0, 20.0, protein_pct=15, fat_pct=25)
    assert any("under the ~1.6 g/kg" in n for n in low.notes)
    cut_low = calc.plan_macros("cut", 2800, 90.0, 20.0, protein_pct=15, fat_pct=25)
    assert any("In a deficit" in n for n in cut_low.notes)
    high = calc.plan_macros("maintain", 3500, 70.0, 12.0, protein_pct=40, fat_pct=20)
    assert any("no clear extra benefit" in n for n in high.notes)
    lowfat = calc.plan_macros("maintain", 2000, 100.0, 15.0, protein_pct=25, fat_pct=15)
    assert any("Fat is under" in n for n in lowfat.notes)


def test_default_mode_unchanged_by_split_option():
    assert calc.plan_macros("cut", 2600, 80.0, 20.0, "standard", 25.0, 1700.0) == calc.plan_macros(
        "cut", 2600, 80.0, 20.0, "standard", 25.0, 1700.0, protein_pct=None
    )
