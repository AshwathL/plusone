"""Pure nutrition / body-composition maths for PlusOne (no Streamlit imports).

Every formula here is a published equation or a transparent rule of thumb;
the Evidence page in the app lists the sources.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import date

import pandas as pd

KCAL_PER_KG_FAT = 7700.0  # classic approximation; real-world is noisier (see Evidence page)

# --------------------------------------------------------------------------- #
# Skinfold body-fat equations
# --------------------------------------------------------------------------- #

SITE_LABELS: dict[str, str] = {
    "chest": "Chest",
    "midaxillary": "Midaxillary",
    "triceps": "Triceps",
    "subscapular": "Subscapular",
    "abdomen": "Abdomen",
    "suprailiac": "Suprailiac",
    "thigh": "Thigh",
    "biceps": "Biceps",
}

SITE_HOWTO: dict[str, str] = {
    "chest": "Diagonal fold, halfway between the armpit crease and the nipple (men: 1/2 the distance).",
    "midaxillary": "Vertical fold on the mid-armpit line, level with the bottom of the breastbone.",
    "triceps": "Vertical fold on the back of the upper arm, halfway between shoulder tip and elbow.",
    "subscapular": "Diagonal fold just below the tip of the shoulder blade.",
    "abdomen": "Vertical fold about 2 cm to the side of the belly button.",
    "suprailiac": "Diagonal fold just above the hip bone, on the line running down from the armpit.",
    "thigh": "Vertical fold on the front of the thigh, halfway between hip crease and top of the kneecap.",
    "biceps": "Vertical fold on the front of the upper arm, level with the triceps site.",
}

METHOD_LABELS: dict[str, str] = {
    "jp7": "Jackson–Pollock 7-site",
    "jp3": "Jackson–Pollock 3-site",
    "dw4": "Durnin–Womersley 4-site",
}

_JP7_SITES = ["chest", "midaxillary", "triceps", "subscapular", "abdomen", "suprailiac", "thigh"]
_JP3_SITES = {"male": ["chest", "abdomen", "thigh"], "female": ["triceps", "suprailiac", "thigh"]}
_DW4_SITES = ["biceps", "triceps", "subscapular", "suprailiac"]


def method_sites(method: str, sex: str) -> list[str]:
    """Skinfold sites needed for a method (JP3 depends on sex)."""
    if method == "jp7":
        return list(_JP7_SITES)
    if method == "jp3":
        return list(_JP3_SITES[sex])
    if method == "dw4":
        return list(_DW4_SITES)
    raise ValueError(f"Unknown method: {method}")


# Durnin & Womersley (1974): density = c - m * log10(sum of 4 skinfolds, mm)
_DW_COEFFS = {
    "male": [(19, 1.1620, 0.0630), (29, 1.1631, 0.0632), (39, 1.1422, 0.0544), (49, 1.1620, 0.0700), (200, 1.1715, 0.0779)],
    "female": [(19, 1.1549, 0.0678), (29, 1.1599, 0.0717), (39, 1.1423, 0.0632), (49, 1.1333, 0.0612), (200, 1.1339, 0.0645)],
}


def siri(density: float) -> float:
    """Siri (1961) two-compartment conversion from body density to % fat."""
    return 495.0 / density - 450.0


def body_density(method: str, sex: str, age: float, sites_mm: dict[str, float]) -> float:
    needed = method_sites(method, sex)
    missing = [s for s in needed if sites_mm.get(s, 0) <= 0]
    if missing:
        raise ValueError("Missing skinfold(s): " + ", ".join(missing))
    total = sum(sites_mm[s] for s in needed)

    if method == "jp7":
        if sex == "male":
            return 1.112 - 0.00043499 * total + 0.00000055 * total**2 - 0.00028826 * age
        return 1.097 - 0.00046971 * total + 0.00000056 * total**2 - 0.00012828 * age
    if method == "jp3":
        if sex == "male":
            return 1.10938 - 0.0008267 * total + 0.0000016 * total**2 - 0.0002574 * age
        return 1.0994921 - 0.0009929 * total + 0.0000023 * total**2 - 0.0001392 * age
    # dw4
    for upper, c, m in _DW_COEFFS[sex]:
        if age <= upper:
            return c - m * math.log10(total)
    raise AssertionError("unreachable")


def body_fat_pct(method: str, sex: str, age: float, sites_mm: dict[str, float]) -> float:
    """Body-fat % from skinfolds (Siri equation applied to the chosen density equation)."""
    return round(siri(body_density(method, sex, age, sites_mm)), 1)


def age_on(birthdate: date, on: date) -> float:
    return (on - birthdate).days / 365.25


BF_CATEGORIES = {
    "male": [(6, "Essential fat"), (14, "Athletic"), (18, "Fit"), (25, "Average"), (100, "Above average")],
    "female": [(14, "Essential fat"), (21, "Athletic"), (25, "Fit"), (32, "Average"), (100, "Above average")],
}


def bf_category(sex: str, bf: float) -> str:
    """ACE-style descriptive band (descriptive, not diagnostic)."""
    for upper, label in BF_CATEGORIES[sex]:
        if bf < upper:
            return label
    return BF_CATEGORIES[sex][-1][1]


def lean_mass(weight_kg: float, bf_pct: float) -> float:
    return weight_kg * (1 - bf_pct / 100)


def fat_mass(weight_kg: float, bf_pct: float) -> float:
    return weight_kg * bf_pct / 100


def goal_weight(weight_kg: float, bf_pct: float, goal_bf_pct: float) -> float:
    """Bodyweight at which today's lean mass would sit at goal body fat."""
    return lean_mass(weight_kg, bf_pct) / (1 - goal_bf_pct / 100)


# --------------------------------------------------------------------------- #
# Weight trend helpers
# --------------------------------------------------------------------------- #


def trend_weights(log: pd.DataFrame, smoothing: float = 0.1) -> pd.Series:
    """Exponentially-smoothed weight (per-day alpha, gap-aware), indexed like ``log``.

    ``log`` needs ``day`` (date-like) and ``weight_kg`` columns, sorted ascending.
    """
    if log.empty:
        return pd.Series(dtype=float)
    days = pd.to_datetime(log["day"])
    out: list[float] = []
    trend = float(log["weight_kg"].iloc[0])
    prev = days.iloc[0]
    for d, w in zip(days, log["weight_kg"], strict=True):
        gap = max((d - prev).days, 0)
        alpha = 1 - (1 - smoothing) ** gap if gap else 0.0
        trend = trend + (float(w) - trend) * alpha
        out.append(trend)
        prev = d
    return pd.Series(out, index=log.index)


def weekly_rate_kg(log: pd.DataFrame, window_days: int = 21, min_points: int = 4, min_span_days: int = 10) -> float | None:
    """Least-squares weight slope in kg/week over the last ``window_days``; None if too little data."""
    if log.empty:
        return None
    d = log.assign(day=pd.to_datetime(log["day"])).sort_values("day")
    d = d[d["day"] >= d["day"].max() - pd.Timedelta(days=window_days)]
    if len(d) < min_points or (d["day"].max() - d["day"].min()).days < min_span_days:
        return None
    x = (d["day"] - d["day"].min()).dt.days.to_numpy(dtype=float)
    y = d["weight_kg"].to_numpy(dtype=float)
    x_mean, y_mean = x.mean(), y.mean()
    denom = ((x - x_mean) ** 2).sum()
    if denom == 0:
        return None
    return float(((x - x_mean) * (y - y_mean)).sum() / denom * 7)


def observed_tdee(log: pd.DataFrame, window_days: int = 28, intake: pd.Series | None = None) -> tuple[float, int] | None:
    """Back out TDEE from intake and weight change: intake - slope*7700.

    Needs >= 10 days with calories logged and a usable weight slope. Returns (kcal, days_used).
    ``intake`` (calories indexed by date, e.g. from the food log) takes precedence over the body log's column.
    """
    if log.empty or "calories" not in log:
        return None
    d = log.assign(day=pd.to_datetime(log["day"])).sort_values("day")
    d = d[d["day"] >= d["day"].max() - pd.Timedelta(days=window_days)]
    cals = d.set_index("day")["calories"].dropna().astype(float)
    if intake is not None and not intake.empty:
        start = d["day"].max() - pd.Timedelta(days=window_days)
        cals = intake[intake.index >= start].astype(float).combine_first(cals)
    if len(cals) < 10:
        return None
    rate = weekly_rate_kg(d, window_days=window_days, min_points=5, min_span_days=12)
    if rate is None:
        return None
    return float(cals.mean() - rate / 7 * KCAL_PER_KG_FAT), int(len(cals))


# --------------------------------------------------------------------------- #
# Energy expenditure
# --------------------------------------------------------------------------- #

NEAT_LEVELS: dict[str, tuple[str, float]] = {
    "desk": ("Mostly sitting (desk job, under ~5k steps)", 1.25),
    "light": ("Lightly active (on your feet some, ~5–8k steps)", 1.35),
    "active": ("Active (lots of walking, ~8–12k steps)", 1.45),
    "heavy": ("Very active (physical job, 12k+ steps)", 1.60),
}


def bmr_mifflin(sex: str, weight_kg: float, height_cm: float, age: float) -> float:
    return 10 * weight_kg + 6.25 * height_cm - 5 * age + (5 if sex == "male" else -161)


def bmr_katch_mcardle(lean_kg: float) -> float:
    return 370 + 21.6 * lean_kg


def bmr_cunningham(lean_kg: float) -> float:
    return 500 + 22 * lean_kg


@dataclass
class Activity:
    neat: str = "light"
    sessions_per_week: int = 4
    session_minutes: int = 60
    cardio_minutes_per_week: int = 0


def exercise_kcal_per_day(weight_kg: float, act: Activity) -> float:
    """Net kcal/day from planned training: ~0.06 kcal/kg/min lifting, ~0.10 kcal/kg/min cardio."""
    lifting = act.sessions_per_week * act.session_minutes * 0.06 * weight_kg
    cardio = act.cardio_minutes_per_week * 0.10 * weight_kg
    return (lifting + cardio) / 7


def bmr_options(sex: str, weight_kg: float, height_cm: float, age: float, lean_kg: float | None) -> dict[str, float]:
    options = {"mifflin": bmr_mifflin(sex, weight_kg, height_cm, age)}
    if lean_kg is not None:
        options["katch"] = bmr_katch_mcardle(lean_kg)
        options["cunningham"] = bmr_cunningham(lean_kg)
    return options


def pick_bmr(options: dict[str, float], method: str) -> str:
    """The equation to use: your choice if it's available, else the best one the data allows."""
    if method != "auto" and method in options:
        return method
    return "cunningham" if "cunningham" in options else "mifflin"


def auto_phase(bf_pct: float | None, goal_bf: float) -> str:
    if bf_pct is None:
        return "maintain"
    return "cut" if bf_pct > goal_bf + 0.2 else "bulk"


BASELINE_STEPS = 2000  # everyday pottering is already inside the sedentary multiplier


def step_kcal(steps: int, weight_kg: float, height_cm: float) -> float:
    """Extra energy from walking: ~0.5 kcal per kg per km, stride ~41.5% of height."""
    km = max(steps - BASELINE_STEPS, 0) * 0.415 * height_cm / 100 / 1000
    return 0.5 * weight_kg * km


def day_burn(bmr: float, weight_kg: float, height_cm: float, steps: int, lifting_minutes: float) -> dict[str, float]:
    """Approximate energy used in one day, split into its parts."""
    parts = {
        "Resting + daily living": bmr * 1.2,
        "Steps": step_kcal(steps, weight_kg, height_cm),
        "Lifting": 0.06 * weight_kg * lifting_minutes,
    }
    return parts


def projected_weekly_change_kg(balances: list[float]) -> float | None:
    """Weight change per week if the average daily (eaten - burned) balance continues."""
    if not balances:
        return None
    return sum(balances) / len(balances) * 7 / KCAL_PER_KG_FAT


def tdee_estimate(bmr: float, weight_kg: float, act: Activity) -> float:
    return bmr * NEAT_LEVELS[act.neat][1] + exercise_kcal_per_day(weight_kg, act)


# --------------------------------------------------------------------------- #
# Macro targets
# --------------------------------------------------------------------------- #

PHASES = {"cut": "Cut", "maintain": "Maintain", "bulk": "Lean bulk"}
PACES = {"gentle": "Gentle", "standard": "Standard", "fast": "Fast"}


PROTEIN_LOW_G_PER_KG = 1.6
PROTEIN_HIGH_G_PER_KG = 2.2


@dataclass
class Targets:
    phase: str
    kcal: float
    protein_g: float
    fat_g: float
    carb_g: float
    tdee: float
    adjustment_kcal: float  # negative = deficit
    rate_pct_week: float  # signed: negative while cutting
    notes: list[str] = field(default_factory=list)

    @property
    def weekly_kcal(self) -> float:
        return self.kcal * 7


def cut_rate_cap(bf_pct: float | None) -> float:
    """Max weekly loss as % bodyweight: 1.0 at >=20% BF, falling to 0.5 at <=12% (Helms 2014: leaner → slower)."""
    if bf_pct is None:
        return 0.75
    return min(1.0, max(0.5, 0.5 + (bf_pct - 12) * 0.0625))


def protein_per_kg_lbm(bf_pct: float) -> float:
    """2.3–3.1 g/kg lean mass in a deficit; leaner → higher (Helms 2014)."""
    return min(3.1, max(2.3, 2.3 + (25 - bf_pct) / 15 * 0.8))


def plan_macros(
    phase: str,
    tdee: float,
    weight_kg: float,
    bf_pct: float | None,
    pace: str = "standard",
    fat_pct: float = 25.0,
    bmr: float | None = None,
    protein_pct: float | None = None,
) -> Targets:
    """Calories + macros for a phase.

    By default protein is set from the evidence (g/kg of lean mass or bodyweight). Pass ``protein_pct`` to use a
    custom split instead: protein and fat take that % of calories and carbs fill the rest.
    """
    notes: list[str] = []
    lbm = lean_mass(weight_kg, bf_pct) if bf_pct is not None else None

    if phase == "cut":
        cap = cut_rate_cap(bf_pct)
        rate = {"gentle": 0.5, "standard": max(0.5, cap * 0.75), "fast": cap}[pace]
        rate = min(rate, cap)
        deficit = rate / 100 * weight_kg * KCAL_PER_KG_FAT / 7
        max_deficit = 0.25 * tdee
        if deficit > max_deficit:
            deficit = max_deficit
            rate = deficit * 7 / KCAL_PER_KG_FAT / weight_kg * 100
            notes.append("Deficit capped at 25% of TDEE to protect training performance and muscle.")
        kcal = tdee - deficit
        floor = max(1400.0, bmr or 0.0)
        if kcal < floor:
            kcal = floor
            deficit = tdee - kcal
            rate = deficit * 7 / KCAL_PER_KG_FAT / weight_kg * 100
            notes.append("Calories held at your BMR floor; use a diet break or slower pace instead of going lower.")
        adjustment, rate_signed = -deficit, -rate
        if lbm is not None and bf_pct is not None:
            protein = max(protein_per_kg_lbm(bf_pct) * lbm, 2.0 * weight_kg)
        else:
            protein = 2.2 * weight_kg
    elif phase == "bulk":
        pct = {"gentle": 0.05, "standard": 0.10, "fast": 0.15}[pace]
        surplus = tdee * pct
        kcal = tdee + surplus
        adjustment = surplus
        rate_signed = surplus * 7 / KCAL_PER_KG_FAT / weight_kg * 100
        protein = 2.0 * weight_kg
        if rate_signed > 0.5:
            notes.append("Projected gain is above 0.5%/week; most of the extra is likely to be fat.")
    else:
        kcal = tdee
        adjustment = 0.0
        rate_signed = 0.0
        protein = 2.0 * weight_kg

    if protein_pct is not None:
        protein = kcal * protein_pct / 100 / 4
        fat = kcal * fat_pct / 100 / 9
        carbs = (kcal - protein * 4 - fat * 9) / 4
        if protein / weight_kg < PROTEIN_LOW_G_PER_KG:
            msg = f"Protein is {protein / weight_kg:.1f} g/kg ({protein / weight_kg / 2.2046:.2f} g/lb), under the ~1.6 g/kg (0.7 g/lb) most studies find useful for keeping and building muscle."
            if phase == "cut":
                msg += " In a deficit it matters even more; consider a higher protein share."
            notes.append(msg)
        elif protein / weight_kg > PROTEIN_HIGH_G_PER_KG:
            notes.append(f"Protein is {protein / weight_kg:.1f} g/kg; above ~2.2 g/kg (1 g/lb) there's no clear extra benefit, so those calories could go to carbs.")
        if fat < 0.6 * weight_kg:
            notes.append("Fat is under ~0.6 g/kg, which can affect hormones and vitamin absorption; consider a higher fat share.")
        if carbs < 0:
            carbs = 0.0
            notes.append("Protein and fat shares add up to more than 100% of calories.")
        return Targets(
            phase=phase, kcal=round(kcal), protein_g=round(protein), fat_g=round(fat), carb_g=round(carbs),
            tdee=round(tdee), adjustment_kcal=round(adjustment), rate_pct_week=round(rate_signed, 2), notes=notes,
        )

    fat = max(kcal * fat_pct / 100 / 9, 0.6 * weight_kg)
    carbs = (kcal - protein * 4 - fat * 9) / 4
    if carbs < 2.0 * weight_kg and phase != "cut":
        notes.append("Carbs are low for hard training; consider reducing fat %.")
    if carbs < 0:
        carbs = 0.0
        notes.append("Calories are too low to fit protein and minimum fat.")
    elif carbs < 2.0 * weight_kg and phase == "cut":
        notes.append("Carbs below ~2 g/kg may hurt training quality; try a gentler pace or lower fat %.")

    return Targets(
        phase=phase,
        kcal=round(kcal),
        protein_g=round(protein),
        fat_g=round(fat),
        carb_g=round(carbs),
        tdee=round(tdee),
        adjustment_kcal=round(adjustment),
        rate_pct_week=round(rate_signed, 2),
        notes=notes,
    )


def manual_targets(phase: str, tdee: float, weight_kg: float, protein_g: float, carb_g: float, fat_g: float) -> Targets:
    """Targets you typed in yourself. Calories follow from the grams (4 / 4 / 9 kcal per gram)."""
    kcal = 4 * protein_g + 4 * carb_g + 9 * fat_g
    adjustment = kcal - tdee
    notes: list[str] = []
    if protein_g / weight_kg < PROTEIN_LOW_G_PER_KG:
        notes.append(f"Protein is {protein_g / weight_kg:.1f} g/kg, under the ~1.6 g/kg most studies find useful for keeping and building muscle.")
    if fat_g < 0.6 * weight_kg:
        notes.append("Fat is under ~0.6 g/kg, which can affect hormones and vitamin absorption.")
    return Targets(
        phase=phase, kcal=round(kcal), protein_g=round(protein_g), fat_g=round(fat_g), carb_g=round(carb_g), tdee=round(tdee),
        adjustment_kcal=round(adjustment), rate_pct_week=round(adjustment * 7 / KCAL_PER_KG_FAT / weight_kg * 100, 2), notes=notes,
    )


# Skinfold body fat is only good to a few percent, so small changes in lean or fat mass may be measurement noise.
NOISE_KG = 1.0


def body_change(log: pd.DataFrame, since: pd.Timestamp | None = None) -> dict | None:
    """Change in weight, body fat, fat mass and lean mass between the first and latest body-fat measurement.

    ``since`` limits it to measurements on or after that date. None until there are two measurements.
    """
    if log.empty:
        return None
    measured = log.dropna(subset=["bf_pct"]).sort_values("day")
    if since is not None:
        measured = measured[measured["day"] >= since]
    if len(measured) < 2:
        return None
    first, last = measured.iloc[0], measured.iloc[-1]
    w0, w1, b0, b1 = float(first["weight_kg"]), float(last["weight_kg"]), float(first["bf_pct"]), float(last["bf_pct"])
    return {
        "from": first["day"], "to": last["day"], "readings": len(measured),
        "weight_kg": w1 - w0, "bf_points": b1 - b0,
        "fat_kg": fat_mass(w1, b1) - fat_mass(w0, b0), "lean_kg": lean_mass(w1, b1) - lean_mass(w0, b0),
    }


def read_change(change: dict) -> str:
    """One honest sentence about what a ``body_change`` result shows."""
    fat, lean = change["fat_kg"], change["lean_kg"]
    fat_moved, lean_moved = abs(fat) >= NOISE_KG, abs(lean) >= NOISE_KG
    if not fat_moved and not lean_moved:
        return "No clear change yet: both differences are within what a caliper can get wrong. Give it a few more weeks."
    if fat_moved and fat < 0 and not lean_moved:
        return "You're losing fat and holding on to your lean mass. That is what a good cut looks like."
    if fat_moved and fat < 0 and lean > 0:
        return "Fat is down and lean mass is up: the best case. Keep doing what you're doing."
    if fat_moved and fat < 0:
        return "Fat is down, but some lean mass went with it. Check protein, keep lifting heavy and consider a slower pace."
    if lean_moved and lean > 0 and fat > lean:
        return "You've gained lean mass, but more fat than that. A smaller surplus would keep the bulk cleaner."
    if lean_moved and lean > 0:
        return "Lean mass is climbing with little fat alongside it. A good bulk."
    if fat_moved and fat > 0:
        return "Fat is up without a clear gain in lean mass. Check your calories against your target."
    return "Lean mass reads lower. Re-measure under the same conditions before reacting to it."


def day_split(targets: Targets, training_days: int, shift: float = 0.08) -> dict[str, dict[str, float]]:
    """Carb-cycle the week: training days get ``shift`` more calories (from carbs), rest days less.

    Weekly calories, protein and fat stay identical.
    """
    training_days = max(0, min(7, training_days))
    rest_days = 7 - training_days
    if training_days in (0, 7):
        return {
            "Every day": {
                "kcal": targets.kcal, "protein_g": targets.protein_g, "fat_g": targets.fat_g, "carb_g": targets.carb_g,
            }
        }
    train_kcal = targets.kcal * (1 + shift)
    rest_kcal = (targets.kcal * 7 - train_kcal * training_days) / rest_days
    out = {}
    for name, kcal in (("Training day", train_kcal), ("Rest day", rest_kcal)):
        carbs = (kcal - targets.protein_g * 4 - targets.fat_g * 9) / 4
        out[name] = {
            "kcal": round(kcal), "protein_g": targets.protein_g, "fat_g": targets.fat_g, "carb_g": round(max(carbs, 0)),
        }
    return out


def weeks_to_goal(weight_kg: float, bf_pct: float, goal_bf_pct: float, rate_pct_week: float) -> float | None:
    """Weeks to reach the goal body fat at a constant loss rate, assuming lean mass is held."""
    if bf_pct <= goal_bf_pct or rate_pct_week <= 0:
        return None
    loss = weight_kg - goal_weight(weight_kg, bf_pct, goal_bf_pct)
    return loss / (rate_pct_week / 100 * weight_kg)


def checkin(phase: str, planned_rate_pct: float, observed_kg_week: float | None, weight_kg: float) -> tuple[str, str]:
    """Compare real weight change with the plan. Returns (status, advice); status in ok/adjust/wait."""
    if observed_kg_week is None:
        return "wait", "Log your weight on 4+ days across 10+ days to unlock the weekly check-in."
    observed = observed_kg_week / weight_kg * 100  # % per week, signed
    if phase == "cut":
        loss = -observed
        target = abs(planned_rate_pct)
        if loss < 0.5 * target:
            return "adjust", f"Losing {loss:.2f}%/week vs {target:.2f}% planned. Trim ~100–150 kcal/day (or add steps), then re-check in 2 weeks."
        if loss > max(1.0, 1.35 * target):
            return "adjust", f"Losing {loss:.2f}%/week, faster than planned. Add ~100–200 kcal/day to protect muscle and training performance."
        return "ok", f"Losing {loss:.2f}%/week vs {target:.2f}% planned. On track, so hold the numbers."
    if phase == "bulk":
        if observed < 0.15:
            return "adjust", f"Gaining {observed:.2f}%/week. Add ~100–150 kcal/day if you want faster lean gain."
        if observed > 0.6:
            return "adjust", f"Gaining {observed:.2f}%/week, which is fast. Trim ~100–200 kcal/day to limit fat gain."
        return "ok", f"Gaining {observed:.2f}%/week, inside the 0.25–0.5% target. Hold the numbers."
    if abs(observed) > 0.25:
        direction = "gaining" if observed > 0 else "losing"
        return "adjust", f"You're {direction} {abs(observed):.2f}%/week at maintenance. Adjust calories by ~{150 if abs(observed) < 0.5 else 250} kcal."
    return "ok", "Weight is stable, so maintenance is about right."


# --------------------------------------------------------------------------- #
# Current composition snapshot (used by the Plan and Body pages)
# --------------------------------------------------------------------------- #


@dataclass
class Composition:
    weight_kg: float  # smoothed trend weight (what the plan is based on)
    raw_weight_kg: float
    bf_pct: float | None  # measured, or estimated now when the measurement is stale
    lean_kg: float | None
    fat_kg: float | None
    measured_bf_pct: float | None
    measured_day: pd.Timestamp | None
    age_days: int | None
    estimated: bool


def latest_composition(log: pd.DataFrame, today: pd.Timestamp, stale_after_days: int = 7) -> Composition | None:
    """Combine the smoothed weight trend with the latest measured body fat.

    If the last measurement is older than ``stale_after_days`` we hold lean mass constant and
    re-derive body fat from today's trend weight (an estimate, flagged as such).
    """
    if log.empty:
        return None
    log = log.sort_values("day").reset_index(drop=True)
    trend = float(trend_weights(log).iloc[-1])
    raw = float(log["weight_kg"].iloc[-1])
    measured = log.dropna(subset=["bf_pct"])
    if measured.empty:
        return Composition(trend, raw, None, None, None, None, None, None, False)
    last = measured.iloc[-1]
    bf = float(last["bf_pct"])
    lean = lean_mass(float(last["weight_kg"]), bf)
    age = int((today - last["day"]).days)
    estimated = age > stale_after_days
    used_bf = bf
    if estimated:
        used_bf = min(max((1 - lean / trend) * 100, 3.0), bf + 5)
        lean = lean_mass(trend, used_bf)
    else:
        lean = lean_mass(trend, used_bf)
    return Composition(trend, raw, round(used_bf, 1), lean, fat_mass(trend, used_bf), bf, last["day"], age, estimated)
