"""Pure training maths for PlusOne: e1RM, double-progression suggestions, PR detection."""

from __future__ import annotations

from dataclasses import dataclass

import pandas as pd


def epley_1rm(weight: float, reps: int) -> float:
    """Estimated one-rep max (Epley). A single is its own 1RM."""
    if reps <= 0 or weight <= 0:
        return 0.0
    if reps == 1:
        return float(weight)
    return float(weight * (1 + reps / 30))


@dataclass
class Suggestion:
    weight_kg: float
    reps: int
    reason: str
    increased: bool = False


def zone(reps: int, rep_min: int, rep_max: int) -> str:
    """Where a set landed against the rep range: "below", "in" or "above" (beat the top)."""
    return "below" if reps < rep_min else "above" if reps > rep_max else "in"


def suggest_next(
    last_sets: list[tuple[float, int]],
    target_sets: int,
    rep_min: int,
    rep_max: int,
    increment_kg: float,
    rule: str = "top",
    assisted: bool = False,
) -> Suggestion | None:
    """Double progression.

    Work inside the rep range at one weight, adding reps until every planned set reaches the
    trigger, then add weight and drop back to the bottom of the range. The trigger is the top of
    the range (``rule="top"``) or one rep beyond it (``rule="above"``).

    ``assisted`` machines count backwards: adding "weight" means taking assistance off (weights are negative).

    ``last_sets`` are the working sets of the previous session for this exercise.
    """
    if not last_sets:
        return None
    top_weight = max(w for w, _ in last_sets)
    at_top = [r for w, r in last_sets if abs(w - top_weight) < 1e-6]
    inc = increment_kg if increment_kg > 0 else 2.5

    need = rep_max + 1 if rule == "above" else rep_max
    if len(at_top) >= target_sets and all(r >= need for r in at_top[:target_sets]):
        what = "take some assistance off" if assisted else "add weight"
        return Suggestion(
            round(top_weight + inc, 2), rep_min,
            f"You got {need} reps on all {target_sets} sets last time, so {what}.", True,
        )
    lowest = min(at_top)
    if lowest < rep_min:
        return Suggestion(top_weight, rep_min, f"Last time dipped under {rep_min} reps. Repeat the weight and rebuild.")
    if lowest >= need:  # beat the range on every logged set, but fewer sets than planned: can't tell yet, so repeat it fully
        return Suggestion(top_weight, lowest, f"You got {lowest} reps. Do all {target_sets} sets at this weight to unlock more {'assistance removed' if assisted else 'weight'}.")
    if lowest >= rep_max:  # only reachable with rule="above": the top is reached, so go one past it
        return Suggestion(top_weight, need, f"At the top of the range. Get {need} reps on every set to unlock more {'assistance removed' if assisted else 'weight'}.")
    return Suggestion(top_weight, min(need, lowest + 1), "Same weight; beat last session by one rep on your weakest set.")


def session_summary(sets: pd.DataFrame) -> pd.DataFrame:
    """One row per (exercise, workout) with top set, e1RM and volume. Expects working sets only."""
    if sets.empty:
        return pd.DataFrame(columns=["workout_id", "day", "exercise_id", "top_weight", "top_reps", "e1rm", "volume", "sets"])
    d = sets.copy()
    load = d["load_kg"] if "load_kg" in d else d["weight_kg"]  # assisted lifts count your bodyweight minus the assistance
    d["e1rm"] = [epley_1rm(w, r) for w, r in zip(load, d["reps"], strict=True)]
    d["volume"] = load * d["reps"]
    idx = d.groupby(["workout_id", "exercise_id"])["e1rm"].idxmax()
    best = d.loc[idx, ["workout_id", "exercise_id", "day", "weight_kg", "reps", "e1rm"]].rename(
        columns={"weight_kg": "top_weight", "reps": "top_reps"}
    )
    agg = d.groupby(["workout_id", "exercise_id"]).agg(volume=("volume", "sum"), sets=("reps", "size")).reset_index()
    return best.merge(agg, on=["workout_id", "exercise_id"]).sort_values("day").reset_index(drop=True)


def strength_change(sets: pd.DataFrame, since: pd.Timestamp | None = None) -> pd.DataFrame:
    """Per exercise: estimated 1RM in the first and latest session of the period (needs two sessions)."""
    columns = ["name", "first_e1rm", "latest_e1rm", "pct"]
    if sets.empty:
        return pd.DataFrame(columns=columns)
    if since is not None:
        sets = sets[sets["day"] >= since]
    rows = []
    for _, mine in sets.groupby("exercise_id"):
        summary = session_summary(mine)
        if len(summary) >= 2 and summary["e1rm"].iloc[0] > 0:
            first, latest = float(summary["e1rm"].iloc[0]), float(summary["e1rm"].iloc[-1])
            rows.append({"name": mine["name"].iloc[0], "first_e1rm": first, "latest_e1rm": latest, "pct": (latest - first) / first * 100})
    return pd.DataFrame(rows, columns=columns).sort_values("pct", ascending=False)


def detect_prs(current: pd.DataFrame, previous: pd.DataFrame) -> list[dict]:
    """PRs in ``current`` working sets versus everything in ``previous``.

    Both frames need exercise_id, name, weight_kg, reps. Returns dicts with name, kind, value.
    """
    prs: list[dict] = []
    if current.empty:
        return prs
    for ex_id, grp in current.groupby("exercise_id"):
        name = grp["name"].iloc[0]
        prev = previous[previous["exercise_id"] == ex_id]
        if prev.empty:
            continue  # first time doing it: nothing to beat
        cur_e1 = max(epley_1rm(w, r) for w, r in zip(grp["weight_kg"], grp["reps"], strict=True))
        prev_e1 = max(epley_1rm(w, r) for w, r in zip(prev["weight_kg"], prev["reps"], strict=True))
        cur_w = grp["weight_kg"].max()
        prev_w = prev["weight_kg"].max()
        if cur_w > prev_w + 1e-6:
            prs.append({"name": name, "kind": "Heaviest set", "value": float(cur_w)})
        elif cur_e1 > prev_e1 + 0.05:
            prs.append({"name": name, "kind": "Est. 1RM", "value": float(cur_e1)})
    return prs
