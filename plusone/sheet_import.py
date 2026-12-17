"""Import workout and weigh-in history from a spreadsheet (a Google Sheet shared by link, or an uploaded .xlsx).

Expected layout: one tab per routine; the first column is the date; then, for each exercise, a weight column
followed by a "Reps" column. A tab with "Weight" and "Body fat" columns is read as weigh-ins.
Everything is parsed into a preview first, so odd cells can be fixed before anything is saved.
"""

from __future__ import annotations

import io
import re
import urllib.request

import pandas as pd

LB_PER_KG = 2.20462262185
MAX_BYTES = 5 * 1024 * 1024

# Sheet column name (lower case) -> (names to try in order, muscle, equipment). The first name that is already in
# the routine for that tab wins, then the first that is in your library; otherwise the last (built-in) name is created for you.
ALIASES: dict[str, tuple[list[str], str, str]] = {
    "pro c.sp rows": (["chest supported upper back rows", "Chest-Supported Row"], "Back", "Machine"),
    "und hnd pl.dwn": (["Underhand Lat Pulldown"], "Back", "Machine"),
    "c.sp sa l.rows": (["chest supported uni lateral lat rows", "Single-Arm Chest-Supported Row"], "Back", "Machine"),
    "hyp ext": (["hyper extension", "Hyperextension"], "Back", "Bodyweight"),
    "bb curls": (["Barbell Curl"], "Biceps", "Barbell"),
    "preacher curls": (["Machine Preacher Curl"], "Biceps", "Machine"),
    "incline curls": (["Incline Dumbbell Curl"], "Biceps", "Dumbbell"),
    "hammer curls": (["Hammer Curl"], "Biceps", "Dumbbell"),
    "back squats": (["Back Squat"], "Quads", "Barbell"),
    "leg ext": (["Leg Extension"], "Quads", "Machine"),
    "hams curls": (["Lying Leg Curl", "Seated Leg Curl"], "Hamstrings", "Machine"),
    "calf raises lp": (["Leg Press Calf Raise"], "Calves", "Machine"),
    "glute ext": (["Glute Extension"], "Glutes", "Machine"),
    "abs core": (["Cable Crunch", "Ab Crunch Machine"], "Core", "Machine"),
    "incline press": (["Iso-Lateral Incline Chest Press"], "Chest", "Machine"),
    "flat db press": (["Dumbbell Bench Press"], "Chest", "Dumbbell"),
    "cable flies": (["Cable Fly"], "Chest", "Cable"),
    "skull crushers": (["Skull Crusher"], "Triceps", "Barbell"),
    "v bar t ext": (["Triceps Pushdown"], "Triceps", "Cable"),
    "ast. dips": (["bw dips / assisted dips", "Assisted Dips (machine)"], "Triceps", "Assisted"),
    "smith machine press": (["Smith Machine Shoulder Press"], "Shoulders", "Smith Machine"),
    "db lateral raises": (["Dumbbell Lateral Raise"], "Shoulders", "Dumbbell"),
    "bb shrugs": (["Barbell Shrug"], "Shoulders", "Barbell"),
    "upright rows": (["upright rows", "Upright Row"], "Shoulders", "Barbell"),
    "seated face pulls": (["Face Pull"], "Shoulders", "Cable"),
}

# Text written inside a weight cell that really names a different exercise: (pattern, names to try, muscle, equipment).
HINTS: list[tuple[str, list[str], str, str]] = [
    (r"\blp\b", ["Leg Press"], "Quads", "Machine"),
    (r"hksq", ["Hack Squat Calf Raise"], "Calves", "Machine"),
    (r"split sq", ["Dumbbell Split Squat"], "Quads", "Dumbbell"),
    (r"walk\w*\s+lunge", ["Dumbbell Walking Lunge"], "Quads", "Dumbbell"),
    (r"\bcable\b", ["Cable Curl"], "Biceps", "Cable"),
]

COLUMNS = ["Import", "Date", "Routine", "Sheet column", "Exercise", "Weight", "Reps", "Note"]


def fetch_google_sheet(url: str) -> bytes:
    """Download a link-shared Google Sheet as .xlsx. Only docs.google.com spreadsheet links are accepted."""
    found = re.match(r"^https://docs\.google\.com/spreadsheets/d/([A-Za-z0-9_-]{20,})", url.strip())
    if not found:
        raise ValueError("That doesn't look like a Google Sheets link (docs.google.com/spreadsheets/d/...).")
    export = f"https://docs.google.com/spreadsheets/d/{found.group(1)}/export?format=xlsx"
    try:
        with urllib.request.urlopen(export, timeout=20) as response:  # noqa: S310 (host is fixed above)
            data = response.read(MAX_BYTES + 1)
    except OSError as e:
        raise ValueError("Couldn't open the sheet. Check that sharing is set to 'Anyone with the link can view'.") from e
    if len(data) > MAX_BYTES:
        raise ValueError("That sheet is too large to import.")
    if not data.startswith(b"PK"):  # an .xlsx is a zip file; a sign-in page is HTML
        raise ValueError("Google didn't return a spreadsheet. Check that sharing is set to 'Anyone with the link can view'.")
    return data


def read_workbook(data: bytes) -> dict[str, pd.DataFrame]:
    if len(data) > MAX_BYTES:
        raise ValueError("That file is too large to import.")
    try:
        return pd.read_excel(io.BytesIO(data), sheet_name=None, dtype=object)
    except Exception as e:  # unreadable or not an Excel file
        raise ValueError("Couldn't read that file as a spreadsheet.") from e


def _blank(cell) -> bool:
    return cell is None or (isinstance(cell, float) and pd.isna(cell)) or (isinstance(cell, str) and not cell.strip())


def _number(cell) -> tuple[float | None, str]:
    """(number, original text if it wasn't a plain number)."""
    if _blank(cell):
        return None, ""
    if isinstance(cell, (int, float)):
        return float(cell), ""
    text = str(cell).strip()
    found = re.search(r"\d+(?:\.\d+)?", text)
    return (float(found.group()) if found else None), text


def _norm(name) -> str:
    return re.sub(r"\s+", " ", str(name).strip().lower())


def _key(name) -> str:
    """Spelling-insensitive key: 'hyper extension', 'Hyper-Extension' and 'hyperextension' all match."""
    return re.sub(r"[^a-z0-9]", "", str(name).lower())


def _resolve(names: list[str], in_routine: dict[str, str], in_library: dict[str, str]) -> str:
    """Prefer an exercise already in this routine, then one in your library, else the first name (to be created)."""
    for pool in (in_routine, in_library):
        for name in names:
            if _key(name) in pool:
                return pool[_key(name)]
    return names[-1]  # the built-in name is listed last


def parse_lifts(
    sheets: dict[str, pd.DataFrame], library: list[str] | None = None, routines: dict[str, list[str]] | None = None
) -> pd.DataFrame:
    """One row per (workout day, exercise) from every routine tab.

    ``library`` is every exercise you have and ``routines`` maps a routine name (lower case) to its exercises, so sheet
    columns land on the exercises your routines already use.
    """
    library_pool = {_key(n): n for n in library or []}
    rows: list[dict] = []
    for tab, frame in sheets.items():
        if frame.empty or _norm(frame.columns[0]) != "date" or any(_norm(c) in ("weight", "body fat %") for c in frame.columns):
            continue
        cols = list(frame.columns[1:])
        i = 0
        while i < len(cols):
            header = cols[i]
            if _norm(header).startswith("reps"):
                i += 1
                continue
            reps_col = cols[i + 1] if i + 1 < len(cols) and _norm(cols[i + 1]).startswith("reps") else None
            i += 2 if reps_col is not None else 1
            in_routine = {_key(n): n for n in (routines or {}).get(_norm(tab), [])}
            names, muscle0, equipment0 = ALIASES.get(_norm(header)) or ([str(header).strip().title()], "Other", "Other")
            default = (_resolve(names, in_routine, library_pool), muscle0, equipment0)
            for _, line in frame.iterrows():
                day = pd.to_datetime(line[frame.columns[0]], errors="coerce")
                weight, wtext = _number(line[header])
                reps, rtext = _number(line[reps_col]) if reps_col is not None else (None, "")
                if pd.isna(day) or (weight is None and reps is None and not wtext and not rtext):
                    continue
                name, muscle, equipment = default
                notes = []
                if wtext:
                    notes.append(f"cell said \"{wtext}\"")
                    for pattern, hinted, hm, he in HINTS:
                        if re.search(pattern, wtext.lower()):
                            name, muscle, equipment = _resolve(hinted, in_routine, library_pool), hm, he
                            break
                if rtext:
                    notes.append(f"reps said \"{rtext}\"")
                    reps = None  # "Failure 2 sets" is not a rep count
                if equipment == "Assisted" and weight is not None:
                    weight = -abs(weight)  # assistance is stored as negative weight
                if weight is None or reps is None or reps <= 0:
                    notes.append("needs a weight and reps")
                rows.append({
                    "Import": weight is not None and reps is not None and reps > 0, "Date": day.normalize(), "Routine": str(tab).strip(),
                    "Sheet column": str(header).strip(), "Exercise": name, "Weight": weight, "Reps": None if reps is None else int(round(reps)),
                    "Note": "; ".join(notes), "_muscle": muscle, "_equipment": equipment, "_stamp": day, "_default": default[0],
                })
    out = pd.DataFrame(rows, columns=[*COLUMNS, "_muscle", "_equipment", "_stamp", "_default"])
    return out.sort_values(["Date", "Routine"]).reset_index(drop=True) if not out.empty else out


def parse_body(sheets: dict[str, pd.DataFrame]) -> pd.DataFrame:
    """Weigh-ins from a tab with Date, Weight and Body fat % columns."""
    rows = []
    for frame in sheets.values():
        names = {_norm(c): c for c in frame.columns}
        if "date" not in names or "weight" not in names:
            continue
        for _, line in frame.iterrows():
            day = pd.to_datetime(line[names["date"]], errors="coerce")
            weight, _ = _number(line[names["weight"]])
            bf, _ = _number(line[names["body fat %"]]) if "body fat %" in names else (None, "")
            if not pd.isna(day) and weight:
                rows.append({"Import": True, "Date": day.normalize(), "Weight": weight, "Body fat %": bf})
    return pd.DataFrame(rows, columns=["Import", "Date", "Weight", "Body fat %"])


def guess_body_unit(body: pd.DataFrame) -> str:
    """A body weight under ~120 is almost certainly kg (an adult weighing 80 lb is not realistic)."""
    return "kg" if not body.empty and body["Weight"].max() <= 120 else "lb"


def column_choices(lifts: pd.DataFrame) -> pd.DataFrame:
    """One row per (routine, sheet column) with the exercise it was matched to; the screen lets you change each."""
    if lifts.empty:
        return pd.DataFrame(columns=["Routine", "Sheet column", "Exercise"])
    first = lifts.drop_duplicates(["Routine", "Sheet column"])
    return first.assign(Exercise=first["_default"])[["Routine", "Sheet column", "Exercise"]].reset_index(drop=True)


def apply_mapping(lifts: pd.DataFrame, mapping: dict[tuple[str, str], str]) -> pd.DataFrame:
    """Point every row of a sheet column at the exercise you chose. Rows whose cell named something specific
    (like "Lp 230" for leg press) keep the exercise that cell named."""
    if lifts.empty or not mapping:
        return lifts
    out = lifts.copy()
    for (routine, column), exercise in mapping.items():
        rows = (out["Routine"] == routine) & (out["Sheet column"] == column) & (out["Exercise"] == out["_default"])
        out.loc[rows, "Exercise"] = exercise
    return out
