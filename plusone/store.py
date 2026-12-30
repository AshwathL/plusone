"""All reads/writes for PlusOne. Weights are always stored in kg."""

from __future__ import annotations

import json
from datetime import date, datetime, timezone

import pandas as pd

from plusone import calc, db, seed, training

# --------------------------------------------------------------------------- #
# Settings
# --------------------------------------------------------------------------- #

DEFAULTS: dict[str, object] = {
    "units": "kg",  # weights lifted in the gym
    "body_units": "kg",  # body weight, fat and lean mass, and measurements (cm for kg, inches for lb)
    "sex": "",
    "birthdate": "",
    "height_cm": 0.0,
    "neat": "light",
    "sessions_per_week": 4,
    "session_minutes": 60,
    "cardio_minutes_per_week": 0,
    "goal_bf": 15.0,
    "phase": "auto",
    "pace": "standard",
    "fat_pct": 25.0,
    "macro_mode": "auto",
    "protein_pct": 25.0,
    "manual_protein_g": 0.0,
    "manual_carb_g": 0.0,
    "manual_fat_g": 0.0,
    "water_goal_ml": 0,  # 0 = about 35 ml per kg
    "glass_ml": 250,
    "step_goal": 8000,
    "progress_rule": "above",  # add weight at: "top" of the rep range, or "above" it (one rep more)
    "manual_tdee": 0.0,  # 0 = calculate
    "retired_foods": "",
    "retired_exercises": "",
    "carb_cycle": False,
    "bmr_method": "auto",
    "rest_default": 90,
    "bulk_ceiling": 18.0,
}


def _parse(key: str, raw: str):
    default = DEFAULTS[key]
    try:
        if isinstance(default, bool):
            return raw == "1"
        if isinstance(default, int):
            return int(float(raw))
        if isinstance(default, float):
            return float(raw)
    except ValueError:
        return default
    return raw


def get_settings() -> dict:
    rows = db.query("SELECT key, value FROM settings")
    stored = dict(zip(rows["key"], rows["value"], strict=True))
    return {k: (_parse(k, stored[k]) if k in stored else v) for k, v in DEFAULTS.items()}


def set_settings(**values) -> None:
    with db.engine().begin() as conn:
        for key, value in values.items():
            if key not in DEFAULTS:
                raise KeyError(key)
            raw = ("1" if value else "0") if isinstance(DEFAULTS[key], bool) else str(value)
            conn.execute(db.text("DELETE FROM settings WHERE key = :k"), {"k": key})
            conn.execute(db.text("INSERT INTO settings (key, value) VALUES (:k, :v)"), {"k": key, "v": raw})


def profile_complete(s: dict) -> bool:
    return bool(s["sex"] and s["birthdate"] and s["height_cm"] > 0)


# --------------------------------------------------------------------------- #
# Exercises
# --------------------------------------------------------------------------- #


def list_exercises() -> pd.DataFrame:
    return db.query("SELECT id, name, muscle, equipment, increment_kg, is_custom FROM exercises ORDER BY muscle, name")


def add_exercise(name: str, muscle: str, equipment: str, increment_kg: float) -> int:
    name = name.strip()
    if not name:
        raise ValueError("Give the exercise a name.")
    existing = db.query("SELECT id FROM exercises WHERE LOWER(name) = :n", n=name.lower())
    if not existing.empty:
        raise ValueError(f"'{name}' already exists.")
    return db.insert_row(db.exercises, name=name, muscle=muscle, equipment=equipment, increment_kg=increment_kg, is_custom=1)


def _is_builtin_exercise(name: str) -> bool:
    return any(row[0].lower() == name.lower() for row in seed.EXERCISES)


def update_exercise(exercise_id: int, name: str, muscle: str, equipment: str, increment_kg: float) -> None:
    """Edit any exercise, built-in or not. History and routines follow it because they reference its id."""
    name = name.strip()
    if not name:
        raise ValueError("Give the exercise a name.")
    clash = db.query("SELECT id FROM exercises WHERE LOWER(name) = :n AND id != :id", n=name.lower(), id=exercise_id)
    if not clash.empty:
        raise ValueError(f"'{name}' already exists.")
    old = str(db.query("SELECT name FROM exercises WHERE id = :id", id=exercise_id)["name"].iloc[0])
    db.execute(
        "UPDATE exercises SET name = :n, muscle = :m, equipment = :e, increment_kg = :i, is_custom = 1 WHERE id = :id",
        n=name, m=muscle, e=equipment, i=increment_kg, id=exercise_id,
    )
    if old.lower() != name.lower() and _is_builtin_exercise(old):
        db.set_retired("retired_exercises", old)


def delete_exercise(exercise_id: int) -> None:
    """Delete an exercise that nothing uses. Ones in a routine or your history can only be renamed."""
    used = db.query(
        "SELECT (SELECT COUNT(*) FROM routine_exercises WHERE exercise_id = :id) AS r, "
        "(SELECT COUNT(*) FROM workout_exercises WHERE exercise_id = :id) + (SELECT COUNT(*) FROM sets WHERE exercise_id = :id) AS w",
        id=exercise_id,
    )
    if int(used["r"].iloc[0]):
        raise ValueError("It's in one of your routines. Remove it there first.")
    if int(used["w"].iloc[0]):
        raise ValueError("You have workout history for it, so it can't be deleted. You can rename it.")
    name = str(db.query("SELECT name FROM exercises WHERE id = :id", id=exercise_id)["name"].iloc[0])
    db.execute("DELETE FROM exercises WHERE id = :id", id=exercise_id)
    if _is_builtin_exercise(name):
        db.set_retired("retired_exercises", name)


def set_exercise_increment(exercise_id: int, increment_kg: float) -> None:
    db.execute("UPDATE exercises SET increment_kg = :i WHERE id = :id", i=increment_kg, id=exercise_id)


# --------------------------------------------------------------------------- #
# Ordering helper
# --------------------------------------------------------------------------- #


def _move(table: str, row_id: int, direction: int, scope_col: str | None = None, scope_val: int | None = None) -> None:
    """Swap a row with its neighbour (direction -1 = up, +1 = down) and renumber positions 0..n-1."""
    where = f"WHERE {scope_col} = :scope" if scope_col else ""
    params = {"scope": scope_val} if scope_col else {}
    ids = db.query(f"SELECT id FROM {table} {where} ORDER BY position, id", **params)["id"].tolist()
    if row_id not in ids:
        return
    i = ids.index(row_id)
    j = i + direction
    if 0 <= j < len(ids):
        ids[i], ids[j] = ids[j], ids[i]
    with db.engine().begin() as conn:
        for pos, id_ in enumerate(ids):
            conn.execute(db.text(f"UPDATE {table} SET position = :p WHERE id = :id"), {"p": pos, "id": int(id_)})


def _next_position(table: str, scope_col: str | None = None, scope_val: int | None = None) -> int:
    where = f"WHERE {scope_col} = :scope" if scope_col else ""
    params = {"scope": scope_val} if scope_col else {}
    row = db.query(f"SELECT COALESCE(MAX(position), -1) + 1 AS p FROM {table} {where}", **params)
    return int(row["p"].iloc[0])


# --------------------------------------------------------------------------- #
# Routines
# --------------------------------------------------------------------------- #


def list_routines() -> pd.DataFrame:
    return db.query(
        """
        SELECT r.id, r.name, r.position, COUNT(re.id) AS n_exercises
        FROM routines r LEFT JOIN routine_exercises re ON re.routine_id = r.id
        GROUP BY r.id, r.name, r.position ORDER BY r.position, r.id
        """
    )


def routine_exercises(routine_id: int) -> pd.DataFrame:
    return db.query(
        """
        SELECT re.id, re.exercise_id, re.position, re.sets, re.rep_min, re.rep_max, re.rest_sec,
               e.name, e.muscle, e.equipment, e.increment_kg
        FROM routine_exercises re JOIN exercises e ON e.id = re.exercise_id
        WHERE re.routine_id = :rid ORDER BY re.position, re.id
        """,
        rid=routine_id,
    )


def create_routine(name: str) -> int:
    name = name.strip()
    if not name:
        raise ValueError("Give the routine a name.")
    return db.insert_row(db.routines, name=name, position=_next_position("routines"))


def rename_routine(routine_id: int, name: str) -> None:
    name = name.strip()
    if not name:
        raise ValueError("Name can't be empty.")
    db.execute("UPDATE routines SET name = :n WHERE id = :id", n=name, id=routine_id)


def delete_routine(routine_id: int) -> None:
    db.execute("DELETE FROM routine_exercises WHERE routine_id = :id", id=routine_id)
    db.execute("UPDATE workouts SET routine_id = NULL WHERE routine_id = :id", id=routine_id)
    db.execute("DELETE FROM routines WHERE id = :id", id=routine_id)


def move_routine(routine_id: int, direction: int) -> None:
    _move("routines", routine_id, direction)


def duplicate_routine(routine_id: int) -> int:
    src = db.query("SELECT name FROM routines WHERE id = :id", id=routine_id)
    new_id = create_routine(f"{src['name'].iloc[0]} (copy)")
    for row in routine_exercises(routine_id).itertuples():
        add_to_routine(new_id, int(row.exercise_id), int(row.sets), int(row.rep_min), int(row.rep_max), int(row.rest_sec))
    return new_id


def add_to_routine(routine_id: int, exercise_id: int, sets: int = 3, rep_min: int = 8, rep_max: int = 12, rest_sec: int = 90) -> int:
    return db.insert_row(
        db.routine_exercises,
        routine_id=routine_id, exercise_id=exercise_id, sets=sets, rep_min=rep_min, rep_max=rep_max, rest_sec=rest_sec,
        position=_next_position("routine_exercises", "routine_id", routine_id),
    )


def update_routine_exercise(row_id: int, sets: int, rep_min: int, rep_max: int, rest_sec: int) -> None:
    if rep_max < rep_min:
        raise ValueError("Max reps must be at least min reps.")
    db.execute(
        "UPDATE routine_exercises SET sets=:s, rep_min=:a, rep_max=:b, rest_sec=:r WHERE id=:id",
        s=sets, a=rep_min, b=rep_max, r=rest_sec, id=row_id,
    )


def remove_routine_exercise(row_id: int) -> None:
    db.execute("DELETE FROM routine_exercises WHERE id = :id", id=row_id)


def move_routine_exercise(row_id: int, routine_id: int, direction: int) -> None:
    _move("routine_exercises", row_id, direction, "routine_id", routine_id)


def apply_template(template_name: str) -> list[int]:
    """Create every routine of a starter template. Returns the new routine ids."""
    tpl = seed.TEMPLATES[template_name]
    have = set(list_exercises()["name"])
    needed = {row[0] for rows in tpl["routines"].values() for row in rows} - have
    if needed:  # you renamed or deleted some of the template's exercises: bring those back
        for ex_name in needed:
            db.set_retired("retired_exercises", ex_name, False)
        db.sync_seed_exercises()
    ex = list_exercises()
    by_name = dict(zip(ex["name"], ex["id"], strict=True))
    ids = []
    for rname, rows in tpl["routines"].items():
        rid = create_routine(rname)
        ids.append(rid)
        for ex_name, n_sets, lo, hi, rest in rows:
            add_to_routine(rid, int(by_name[ex_name]), n_sets, lo, hi, rest)
    return ids


# --------------------------------------------------------------------------- #
# Workouts
# --------------------------------------------------------------------------- #


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S")


def active_workout() -> dict | None:
    df = db.query("SELECT * FROM workouts WHERE finished_at IS NULL ORDER BY id DESC LIMIT 1")
    return None if df.empty else df.iloc[0].to_dict()


def start_workout(routine_id: int | None, today: date) -> int:
    name = "Quick workout"
    rows = pd.DataFrame()
    if routine_id is not None:
        name = str(db.query("SELECT name FROM routines WHERE id = :id", id=routine_id)["name"].iloc[0])
        rows = routine_exercises(routine_id)
    wid = db.insert_row(
        db.workouts, routine_id=routine_id, name=name, day=today.isoformat(), started_at=utc_now(), finished_at=None, notes=""
    )
    for i, r in enumerate(rows.itertuples()):
        db.insert_row(
            db.workout_exercises, workout_id=wid, exercise_id=int(r.exercise_id), position=i,
            sets=int(r.sets), rep_min=int(r.rep_min), rep_max=int(r.rep_max), rest_sec=int(r.rest_sec),
        )
    return wid


def workout_exercises(workout_id: int) -> pd.DataFrame:
    return db.query(
        """
        SELECT we.id, we.exercise_id, we.position, we.sets, we.rep_min, we.rep_max, we.rest_sec,
               e.name, e.muscle, e.equipment, e.increment_kg
        FROM workout_exercises we JOIN exercises e ON e.id = we.exercise_id
        WHERE we.workout_id = :wid ORDER BY we.position, we.id
        """,
        wid=workout_id,
    )


def add_workout_exercise(workout_id: int, exercise_id: int, sets: int = 3, rep_min: int = 8, rep_max: int = 12, rest_sec: int = 90) -> int:
    return db.insert_row(
        db.workout_exercises, workout_id=workout_id, exercise_id=exercise_id, sets=sets, rep_min=rep_min, rep_max=rep_max,
        rest_sec=rest_sec, position=_next_position("workout_exercises", "workout_id", workout_id),
    )


def remove_workout_exercise(we_id: int) -> None:
    db.execute("DELETE FROM sets WHERE workout_exercise_id = :id", id=we_id)
    db.execute("DELETE FROM workout_exercises WHERE id = :id", id=we_id)


def workout_sets(workout_id: int) -> pd.DataFrame:
    return db.query(
        "SELECT id, workout_exercise_id, exercise_id, set_no, weight_kg, reps, warmup FROM sets WHERE workout_id = :wid ORDER BY workout_exercise_id, set_no, id",
        wid=workout_id,
    )


def log_set(workout_id: int, we_id: int, exercise_id: int, weight_kg: float, reps: int, warmup: bool) -> int:
    n = db.query("SELECT COUNT(*) AS n FROM sets WHERE workout_exercise_id = :id", id=we_id)["n"].iloc[0]
    return db.insert_row(
        db.sets, workout_id=workout_id, workout_exercise_id=we_id, exercise_id=exercise_id, set_no=int(n) + 1,
        weight_kg=float(weight_kg), reps=int(reps), warmup=int(warmup), created_at=utc_now(),
    )


def undo_last_set(we_id: int) -> None:
    last = db.query("SELECT MAX(id) AS id FROM sets WHERE workout_exercise_id = :id", id=we_id)["id"].iloc[0]
    if pd.notna(last):
        db.execute("DELETE FROM sets WHERE id = :id", id=int(last))


def finish_workout(workout_id: int, notes: str = "") -> None:
    db.execute("UPDATE workouts SET finished_at = :f, notes = :n WHERE id = :id", f=utc_now(), n=notes, id=workout_id)


def discard_workout(workout_id: int) -> None:
    db.execute("DELETE FROM sets WHERE workout_id = :id", id=workout_id)
    db.execute("DELETE FROM workout_exercises WHERE workout_id = :id", id=workout_id)
    db.execute("DELETE FROM workouts WHERE id = :id", id=workout_id)


def delete_workout(workout_id: int) -> None:
    discard_workout(workout_id)


def workout_detail(workout_id: int) -> pd.DataFrame:
    """Every set (warm-ups included) of a workout with its exercise name."""
    return db.query(
        """
        SELECT s.id AS set_id, e.name, s.set_no, s.weight_kg, s.reps, s.warmup, we.position
        FROM sets s JOIN exercises e ON e.id = s.exercise_id JOIN workout_exercises we ON we.id = s.workout_exercise_id
        WHERE s.workout_id = :wid ORDER BY we.position, s.set_no, s.id
        """,
        wid=workout_id,
    )


def update_set(set_id: int, weight_kg: float, reps: int) -> None:
    db.execute("UPDATE sets SET weight_kg = :w, reps = :r WHERE id = :id", w=float(weight_kg), r=int(reps), id=set_id)


def delete_set(set_id: int) -> None:
    db.execute("DELETE FROM sets WHERE id = :id", id=set_id)


def last_sessions(exercise_ids: list[int], exclude_workout_id: int) -> dict[int, dict]:
    """Most recent finished session per exercise: {exercise_id: {"day": str, "sets": [(kg, reps), ...]}}."""
    if not exercise_ids:
        return {}
    df = db.query(
        """
        SELECT s.exercise_id, s.workout_id, s.weight_kg, s.reps, s.set_no, w.day, w.started_at
        FROM sets s JOIN workouts w ON w.id = s.workout_id
        WHERE w.finished_at IS NOT NULL AND s.warmup = 0 AND s.workout_id <> :wid AND s.exercise_id IN :ids
        """,
        wid=exclude_workout_id, ids=[int(i) for i in exercise_ids],
    )
    out: dict[int, dict] = {}
    for ex_id, grp in df.groupby("exercise_id"):
        latest = grp.sort_values(["started_at", "workout_id"]).iloc[-1]["workout_id"]
        cur = grp[grp["workout_id"] == latest].sort_values("set_no")
        out[int(ex_id)] = {"day": str(cur["day"].iloc[0]), "sets": list(zip(cur["weight_kg"], cur["reps"].astype(int), strict=True))}
    return out


def routine_order() -> list[int]:
    """Routine ids in the order to train them: the one after your last finished workout first, the rest following
    in routine order, so the routine you just did ends up last."""
    routines = list_routines()
    ids = routines["id"].astype(int).tolist() if not routines.empty else []
    if not ids:
        return []
    last = db.query(
        "SELECT routine_id FROM workouts WHERE finished_at IS NOT NULL AND routine_id IS NOT NULL ORDER BY started_at DESC, id DESC LIMIT 1"
    )
    if last.empty or int(last["routine_id"].iloc[0]) not in ids:
        return ids
    start = (ids.index(int(last["routine_id"].iloc[0])) + 1) % len(ids)
    return ids[start:] + ids[:start]


def next_routine_id() -> int | None:
    order = routine_order()
    return order[0] if order else None


def recent_workouts(limit: int = 20) -> pd.DataFrame:
    return db.query(
        """
        SELECT w.id, w.name, w.day, w.started_at, w.finished_at, w.notes,
               COALESCE(SUM(CASE WHEN s.warmup = 0 AND s.weight_kg > 0 THEN s.weight_kg * s.reps END), 0) AS volume,
               COUNT(CASE WHEN s.warmup = 0 THEN s.id END) AS n_sets
        FROM workouts w LEFT JOIN sets s ON s.workout_id = w.id
        WHERE w.finished_at IS NOT NULL
        GROUP BY w.id, w.name, w.day, w.started_at, w.finished_at, w.notes
        ORDER BY w.started_at DESC, w.id DESC LIMIT :n
        """,
        n=limit,
    )


def sets_frame(include_active: bool = False) -> pd.DataFrame:
    """Every working set with exercise + workout info (finished workouts unless include_active)."""
    where = "" if include_active else "AND w.finished_at IS NOT NULL"
    df = db.query(
        f"""
        SELECT s.id AS set_id, s.workout_id, s.set_no, s.exercise_id, s.weight_kg, s.reps,
               e.name, e.muscle, e.equipment, w.day, w.started_at, w.name AS workout_name
        FROM sets s JOIN exercises e ON e.id = s.exercise_id JOIN workouts w ON w.id = s.workout_id
        WHERE s.warmup = 0 {where} ORDER BY w.started_at, s.id
        """
    )
    df["day"] = pd.to_datetime(df["day"])
    df["load_kg"] = df["weight_kg"]  # what you actually lifted: for assisted machines, bodyweight minus the assistance
    assisted = df["equipment"] == "Assisted"
    body = body_frame() if assisted.any() else pd.DataFrame()
    if not body.empty:
        trend = pd.DataFrame({"day": body["day"], "bodyweight": calc.trend_weights(body).to_numpy()}).sort_values("day")
        nearest = pd.merge_asof(df.loc[assisted, ["day"]].reset_index().sort_values("day"), trend, on="day", direction="nearest")
        df.loc[assisted, "load_kg"] = df.loc[assisted, "weight_kg"] + nearest.set_index("index")["bodyweight"]
    return df


def workout_prs(workout_id: int) -> list[dict]:
    frame = sets_frame(include_active=True)
    cur = frame[frame["workout_id"] == workout_id]
    started = db.query("SELECT started_at FROM workouts WHERE id = :id", id=workout_id)["started_at"].iloc[0]
    earlier = (frame["started_at"] < started) | ((frame["started_at"] == started) & (frame["workout_id"] < workout_id))
    prev = frame[(frame["workout_id"] != workout_id) & earlier]
    return training.detect_prs(cur, prev)


# --------------------------------------------------------------------------- #
# Body log
# --------------------------------------------------------------------------- #


def body_frame() -> pd.DataFrame:
    df = db.query("SELECT id, day, weight_kg, bf_pct, bf_method, sites, calories, notes FROM body_log ORDER BY day")
    df["day"] = pd.to_datetime(df["day"])
    return df


def save_body_entry(
    day: date, weight_kg: float, bf_pct: float | None = None, bf_method: str | None = None,
    sites: dict | None = None, calories: float | None = None, notes: str = "",
) -> None:
    with db.engine().begin() as conn:
        conn.execute(db.text("DELETE FROM body_log WHERE day = :d"), {"d": day.isoformat()})
        conn.execute(
            db.insert(db.body_log).values(
                day=day.isoformat(), weight_kg=float(weight_kg), bf_pct=bf_pct, bf_method=bf_method,
                sites=json.dumps(sites) if sites else None, calories=calories, notes=notes,
            )
        )


def update_body_entry(entry_id: int, weight_kg: float, bf_pct: float | None, calories: float | None, notes: str) -> None:
    db.execute(
        "UPDATE body_log SET weight_kg=:w, bf_pct=:b, calories=:c, notes=:n WHERE id=:id",
        w=float(weight_kg), b=bf_pct, c=calories, n=notes, id=entry_id,
    )


def move_body_entry(entry_id: int, new_day: date) -> None:
    """Change the date of a weigh-in (for example one saved under the wrong day)."""
    clash = db.query("SELECT id FROM body_log WHERE day = :d AND id != :id", d=new_day.isoformat(), id=entry_id)
    if not clash.empty:
        raise ValueError(f"You already have an entry on {new_day:%d %b %Y}. Delete or edit that one first.")
    db.execute("UPDATE body_log SET day = :d WHERE id = :id", d=new_day.isoformat(), id=entry_id)


LB_PER_KG = 2.20462262185


def _rep_range(typical_reps: float) -> tuple[int, int]:
    """A rep range that fits what you actually do, for routines created from imported history."""
    for limit, rng in ((12, (8, 12)), (15, (12, 15)), (20, (15, 20))):
        if typical_reps <= limit:
            return rng
    return 20, 25


IMPORT_NOTE = "Imported from a spreadsheet."


def import_context() -> tuple[list[str], dict[str, list[str]]]:
    """(every exercise name, routine name in lower case -> its exercises), for matching sheet columns."""
    routines = {
        str(r["name"]).lower(): [str(n) for n in routine_exercises(int(r["id"]))["name"]] for r in list_routines().to_dict("records")
    }
    return [str(n) for n in list_exercises()["name"]], routines


def delete_imported_workouts() -> int:
    """Remove workouts made by an earlier spreadsheet import (so it can be redone with better matching)."""
    ids = [int(i) for i in db.query("SELECT id FROM workouts WHERE notes = :n", n=IMPORT_NOTE)["id"]]
    if ids:
        with db.engine().begin() as conn:
            for table in (db.sets, db.workout_exercises):
                conn.execute(table.delete().where(table.c.workout_id.in_(ids)))
            conn.execute(db.workouts.delete().where(db.workouts.c.id.in_(ids)))
    return len(ids)


def import_history(
    lifts: pd.DataFrame, body: pd.DataFrame, lift_unit: str = "lb", body_unit: str = "kg", replace_earlier: bool = False
) -> dict[str, int]:
    """Save a reviewed spreadsheet preview (see ``sheet_import``). Safe to repeat: a workout that already exists
    for the same routine and day is skipped (or replaced, with ``replace_earlier``). Weights are converted to kg."""
    removed = delete_imported_workouts() if replace_earlier else 0

    def to_kg(value: float, unit: str) -> float:
        return float(value) / LB_PER_KG if unit == "lb" else float(value)

    counts = dict.fromkeys(("workouts", "sets", "new_exercises", "new_routines", "skipped_workouts", "weigh_ins"), 0)
    counts["replaced"] = removed
    lifts = lifts[lifts["Import"].astype(bool)] if not lifts.empty else lifts
    if not lifts.empty:
        known = {str(n).lower(): int(i) for n, i in zip(list_exercises()["name"], list_exercises()["id"], strict=True)}
        for _, row in lifts.drop_duplicates("Exercise").iterrows():
            if str(row["Exercise"]).lower() not in known:
                known[str(row["Exercise"]).lower()] = db.insert_row(
                    db.exercises, name=str(row["Exercise"]).strip(), muscle=row.get("_muscle") or "Other",
                    equipment=row.get("_equipment") or "Other", increment_kg=2.5, is_custom=1,
                )
                counts["new_exercises"] += 1
        for _, row in lifts.drop_duplicates("Exercise").iterrows():  # assisted exercises must be flagged so bodyweight is counted
            if row.get("_equipment") == "Assisted":
                db.execute("UPDATE exercises SET equipment = 'Assisted' WHERE id = :i AND equipment <> 'Assisted'", i=known[str(row["Exercise"]).lower()])
        routines = {str(n).lower(): int(i) for n, i in zip(list_routines()["name"], list_routines()["id"], strict=True)}
        for name, group in lifts.groupby("Routine", sort=False):
            if str(name).lower() not in routines:
                rid = create_routine(str(name))
                routines[str(name).lower()] = rid
                counts["new_routines"] += 1
                for ex_name in group["Exercise"].drop_duplicates():
                    lo, hi = _rep_range(group.loc[group["Exercise"] == ex_name, "Reps"].median())
                    add_to_routine(rid, known[str(ex_name).lower()], 3, lo, hi, 90)
        for (day, name), group in lifts.groupby(["Date", "Routine"], sort=True):
            iso = pd.Timestamp(day).date().isoformat()
            if not db.query("SELECT id FROM workouts WHERE day = :d AND LOWER(name) = :n", d=iso, n=str(name).lower()).empty:
                counts["skipped_workouts"] += 1
                continue
            rid = routines[str(name).lower()]
            planned = routine_exercises(rid).set_index("exercise_id")
            started = pd.Timestamp(group["_stamp"].iloc[0]).to_pydatetime().replace(tzinfo=None)
            wid = db.insert_row(
                db.workouts, routine_id=rid, name=str(name), day=iso, started_at=started.strftime("%Y-%m-%dT%H:%M:%S"),
                finished_at=(started + pd.Timedelta(minutes=1)).strftime("%Y-%m-%dT%H:%M:%S"), notes=IMPORT_NOTE,
            )
            counts["workouts"] += 1
            for position, (ex_name, sets) in enumerate(group.groupby("Exercise", sort=False)):
                ex_id = known[str(ex_name).lower()]
                plan = planned.loc[ex_id] if ex_id in planned.index else None
                we = db.insert_row(
                    db.workout_exercises, workout_id=wid, exercise_id=ex_id, position=position,
                    sets=int(plan["sets"]) if plan is not None else 3, rep_min=int(plan["rep_min"]) if plan is not None else 8,
                    rep_max=int(plan["rep_max"]) if plan is not None else 12, rest_sec=int(plan["rest_sec"]) if plan is not None else 90,
                )
                for n, (_, s) in enumerate(sets.iterrows(), start=1):
                    db.insert_row(
                        db.sets, workout_id=wid, workout_exercise_id=we, exercise_id=ex_id, set_no=n,
                        weight_kg=to_kg(s["Weight"], lift_unit), reps=int(s["Reps"]), warmup=0, created_at=started.strftime("%Y-%m-%dT%H:%M:%S"),
                    )
                    counts["sets"] += 1
    if not body.empty:
        for _, row in body[body["Import"].astype(bool)].iterrows():
            bf = None if pd.isna(row["Body fat %"]) else float(row["Body fat %"])
            save_body_entry(pd.Timestamp(row["Date"]).date(), to_kg(row["Weight"], body_unit), bf, "manual" if bf else None)
            counts["weigh_ins"] += 1
    return counts


def delete_body_entries(ids: list[int]) -> None:
    if ids:
        db.execute("DELETE FROM body_log WHERE id IN :ids", ids=[int(i) for i in ids])


CORE_TABLES = ["exercises", "routines", "routine_exercises", "workouts", "workout_exercises", "sets", "body_log", "settings"]
OPTIONAL_TABLES = ["foods", "recipe_items", "food_log", "day_log", "meal_slots", "plan_items", "tape_log"]  # absent from older backups
TABLE_ORDER = CORE_TABLES + OPTIONAL_TABLES


def _py(value, column):
    """CSV cell -> value suitable for the column type (NaN -> None, floats that are whole -> int)."""
    if value is None or (isinstance(value, float) and pd.isna(value)):
        # CSV can't tell an empty string from a missing value; required text columns get "" back.
        return "" if not column.nullable and column.type.python_type is str else None
    kind = column.type.python_type
    if kind is int:
        return int(float(value))
    if kind is float:
        return float(value)
    return str(value)


def import_tables(tables: dict[str, pd.DataFrame]) -> dict[str, int]:
    """Replace your data with a backup made by ``export_tables``. All core tables are required; food tables are
    replaced only if the backup has them.

    All-or-nothing: runs in one transaction, so a bad file leaves your data untouched.
    Returns row counts per table.
    """
    missing = [f"{name}.csv" for name in CORE_TABLES if name not in tables]
    if missing:
        raise ValueError("This doesn't look like a complete PlusOne backup (missing " + ", ".join(missing) + ").")
    present = [name for name in TABLE_ORDER if name in tables]
    prepared: dict[str, list[dict]] = {}
    for name in present:
        table = db.metadata.tables[name]
        frame = tables[name]
        extra = set(frame.columns) - set(table.columns.keys())
        if extra:
            raise ValueError(f"{name}.csv has unexpected columns: {', '.join(sorted(extra))}")
        prepared[name] = [
            {col: _py(row[col], table.columns[col]) for col in frame.columns} for row in frame.to_dict("records")
        ]
    with db.engine().begin() as conn:
        for name in reversed(present):
            conn.execute(db.metadata.tables[name].delete())
        for name in present:
            if prepared[name]:
                conn.execute(db.insert(db.metadata.tables[name]), prepared[name])
            if conn.dialect.name == "postgresql" and "id" in db.metadata.tables[name].columns:
                # rows came with their own ids, so move the id counter past them or the next insert would collide
                conn.execute(db.text(
                    f"SELECT setval(pg_get_serial_sequence('\"{name}\"', 'id'), COALESCE(MAX(id), 1), COUNT(*) > 0) FROM \"{name}\""
                ))
    db.sync_seed_exercises()  # an older backup may predate newer built-in exercises
    db.sync_seed_foods()
    return {name: len(rows) for name, rows in prepared.items()}


TAPE_SITES = {"waist_cm": "Waist", "chest_cm": "Chest", "arm_cm": "Upper arm", "thigh_cm": "Thigh", "hips_cm": "Hips"}


def tape_frame() -> pd.DataFrame:
    df = db.query("SELECT * FROM tape_log ORDER BY day")
    df["day"] = pd.to_datetime(df["day"])
    for col in TAPE_SITES:
        df[col] = pd.to_numeric(df[col])
    return df


def save_tape(day: date, values_cm: dict[str, float]) -> None:
    """Save the sites you measured (values above 0). Sites you leave blank keep what was saved for that day."""
    measured = {k: float(v) for k, v in values_cm.items() if k in TAPE_SITES and v and v > 0}
    if not measured:
        return
    with db.engine().begin() as conn:
        row = conn.execute(db.tape_log.select().where(db.tape_log.c.day == day.isoformat())).mappings().first()
        if row:
            conn.execute(db.tape_log.update().where(db.tape_log.c.day == day.isoformat()).values(**measured))
        else:
            conn.execute(db.insert(db.tape_log).values(day=day.isoformat(), **measured))


def export_tables() -> dict[str, pd.DataFrame]:
    return {name: db.query(f"SELECT * FROM {name}") for name in TABLE_ORDER}  # names are our own constants
