"""Built-in exercise library and starter routines."""

from __future__ import annotations

MUSCLES = ["Chest", "Back", "Shoulders", "Biceps", "Triceps", "Quads", "Hamstrings", "Glutes", "Calves", "Core", "Forearms"]
EQUIPMENT = ["Barbell", "Dumbbell", "Machine", "Smith Machine", "Cable", "Bodyweight", "Assisted", "Other"]

# name, muscle, equipment, increment (kg)
EXERCISES: list[tuple[str, str, str, float]] = [
    # Chest
    ("Barbell Bench Press", "Chest", "Barbell", 2.5),
    ("Incline Barbell Bench Press", "Chest", "Barbell", 2.5),
    ("Dumbbell Bench Press", "Chest", "Dumbbell", 2.0),
    ("Incline Dumbbell Press", "Chest", "Dumbbell", 2.0),
    ("Machine Chest Press", "Chest", "Machine", 2.5),
    ("Pec Deck Fly", "Chest", "Machine", 2.5),
    ("Cable Fly", "Chest", "Cable", 2.5),
    ("Push-up", "Chest", "Bodyweight", 2.5),
    # Back
    ("Deadlift", "Back", "Barbell", 5.0),
    ("Barbell Row", "Back", "Barbell", 2.5),
    ("One-Arm Dumbbell Row", "Back", "Dumbbell", 2.0),
    ("Chest-Supported Row", "Back", "Machine", 2.5),
    ("Seated Cable Row", "Back", "Cable", 2.5),
    ("T-Bar Row", "Back", "Barbell", 2.5),
    ("Lat Pulldown", "Back", "Cable", 2.5),
    ("Pull-up", "Back", "Bodyweight", 2.5),
    ("Chin-up", "Back", "Bodyweight", 2.5),
    ("Straight-Arm Pulldown", "Back", "Cable", 2.5),
    # Shoulders
    ("Overhead Press", "Shoulders", "Barbell", 2.5),
    ("Seated Dumbbell Shoulder Press", "Shoulders", "Dumbbell", 2.0),
    ("Machine Shoulder Press", "Shoulders", "Machine", 2.5),
    ("Dumbbell Lateral Raise", "Shoulders", "Dumbbell", 1.0),
    ("Cable Lateral Raise", "Shoulders", "Cable", 1.25),
    ("Rear Delt Fly", "Shoulders", "Machine", 2.5),
    ("Face Pull", "Shoulders", "Cable", 2.5),
    ("Barbell Shrug", "Shoulders", "Barbell", 5.0),
    # Biceps
    ("Barbell Curl", "Biceps", "Barbell", 2.5),
    ("Dumbbell Curl", "Biceps", "Dumbbell", 1.0),
    ("Incline Dumbbell Curl", "Biceps", "Dumbbell", 1.0),
    ("Hammer Curl", "Biceps", "Dumbbell", 1.0),
    ("Machine Preacher Curl", "Biceps", "Machine", 2.5),
    ("Cable Curl", "Biceps", "Cable", 2.5),
    # Triceps
    ("Triceps Pushdown", "Triceps", "Cable", 2.5),
    ("Overhead Cable Triceps Extension", "Triceps", "Cable", 2.5),
    ("Skull Crusher", "Triceps", "Barbell", 2.5),
    ("Close-Grip Bench Press", "Triceps", "Barbell", 2.5),
    ("Weighted Dip", "Triceps", "Bodyweight", 2.5),
    # Quads
    ("Back Squat", "Quads", "Barbell", 2.5),
    ("Front Squat", "Quads", "Barbell", 2.5),
    ("Leg Press", "Quads", "Machine", 5.0),
    ("Hack Squat", "Quads", "Machine", 5.0),
    ("Leg Extension", "Quads", "Machine", 2.5),
    ("Bulgarian Split Squat", "Quads", "Dumbbell", 2.0),
    ("Goblet Squat", "Quads", "Dumbbell", 2.0),
    ("Walking Lunge", "Quads", "Dumbbell", 2.0),
    # Hamstrings
    ("Romanian Deadlift", "Hamstrings", "Barbell", 2.5),
    ("Lying Leg Curl", "Hamstrings", "Machine", 2.5),
    ("Seated Leg Curl", "Hamstrings", "Machine", 2.5),
    ("Good Morning", "Hamstrings", "Barbell", 2.5),
    # Glutes
    ("Barbell Hip Thrust", "Glutes", "Barbell", 5.0),
    ("Cable Pull-Through", "Glutes", "Cable", 2.5),
    ("Hip Abduction Machine", "Glutes", "Machine", 2.5),
    # Calves
    ("Standing Calf Raise", "Calves", "Machine", 5.0),
    ("Seated Calf Raise", "Calves", "Machine", 2.5),
    # Core
    ("Cable Crunch", "Core", "Cable", 2.5),
    ("Hanging Leg Raise", "Core", "Bodyweight", 2.5),
    ("Ab Wheel Rollout", "Core", "Bodyweight", 2.5),
    # Forearms
    ("Wrist Curl", "Forearms", "Dumbbell", 1.0),
    ("Reverse Curl", "Forearms", "Barbell", 2.5),

    # --- Assisted machines: log the assistance as a NEGATIVE weight; it counts up to bodyweight (0), then added weight ---
    ("Assisted Dips (machine)", "Triceps", "Assisted", 5.0),
    ("Assisted Pull-Ups (machine)", "Back", "Assisted", 5.0),
    # --- Lat pulldown machine (rows work on the same machine; underhand variations included) ---
    ("Underhand Lat Pulldown", "Back", "Machine", 2.5),
    ("Neutral-Grip Lat Pulldown", "Back", "Machine", 2.5),
    ("Single-Arm Lat Pulldown", "Back", "Machine", 2.5),
    ("Lat Pulldown Machine Row", "Back", "Machine", 2.5),
    ("Underhand Lat Pulldown Machine Row", "Back", "Machine", 2.5),
    # --- Iso-lateral machine: incline press on one side, unilateral pulldowns on the other ---
    ("Iso-Lateral Incline Chest Press", "Chest", "Machine", 2.5),
    ("Iso-Lateral Underhand Lat Pulldown", "Back", "Machine", 2.5),
    ("Iso-Lateral Overhand Lat Pulldown", "Back", "Machine", 2.5),
    # --- Hack squat machine: quads, plus glute / hamstring stances and calf raises ---
    ("Reverse Hack Squat", "Glutes", "Machine", 5.0),
    ("Hack Squat (High Foot Stance)", "Hamstrings", "Machine", 5.0),
    ("Hack Squat Calf Raise", "Calves", "Machine", 5.0),
    # --- Preacher curls ---
    ("EZ-Bar Preacher Curl", "Biceps", "Barbell", 2.5),
    ("Dumbbell Preacher Curl", "Biceps", "Dumbbell", 1.0),
    # --- Smith machine: chest ---
    ("Smith Machine Flat Bench Press", "Chest", "Smith Machine", 2.5),
    ("Smith Machine Incline Bench Press", "Chest", "Smith Machine", 2.5),
    ("Smith Machine Decline Bench Press", "Chest", "Smith Machine", 2.5),
    # --- Smith machine: back ---
    ("Smith Machine Bent-Over Row", "Back", "Smith Machine", 2.5),
    ("Smith Machine Inverted Row", "Back", "Smith Machine", 2.5),
    ("Smith Machine Rack Pull", "Back", "Smith Machine", 5.0),
    ("Smith Machine Shrug", "Shoulders", "Smith Machine", 5.0),
    # --- Smith machine: shoulders ---
    ("Smith Machine Shoulder Press", "Shoulders", "Smith Machine", 2.5),
    ("Smith Machine Upright Row", "Shoulders", "Smith Machine", 2.5),
    # --- Smith machine: legs ---
    ("Smith Machine Squat", "Quads", "Smith Machine", 2.5),
    ("Smith Machine Front Squat", "Quads", "Smith Machine", 2.5),
    ("Smith Machine Split Squat", "Quads", "Smith Machine", 2.5),
    ("Smith Machine Bulgarian Split Squat", "Quads", "Smith Machine", 2.5),
    ("Smith Machine Reverse Lunge", "Quads", "Smith Machine", 2.5),
    ("Smith Machine Romanian Deadlift", "Hamstrings", "Smith Machine", 2.5),
    ("Smith Machine Hip Thrust", "Glutes", "Smith Machine", 5.0),
    ("Smith Machine Calf Raise", "Calves", "Smith Machine", 5.0),
    # --- Smith machine: triceps ---
    ("Smith Machine Close-Grip Bench Press", "Triceps", "Smith Machine", 2.5),
    # --- Dumbbells: chest ---
    ("Decline Dumbbell Press", "Chest", "Dumbbell", 2.0),
    ("Dumbbell Fly", "Chest", "Dumbbell", 1.0),
    ("Incline Dumbbell Fly", "Chest", "Dumbbell", 1.0),
    ("Dumbbell Squeeze Press", "Chest", "Dumbbell", 2.0),
    ("Dumbbell Floor Press", "Chest", "Dumbbell", 2.0),
    # --- Dumbbells: back ---
    ("Bent-Over Dumbbell Row", "Back", "Dumbbell", 2.0),
    ("Chest-Supported Dumbbell Row", "Back", "Dumbbell", 2.0),
    ("Dumbbell Pullover", "Back", "Dumbbell", 2.0),
    ("Dumbbell Shrug", "Shoulders", "Dumbbell", 2.0),
    # --- Dumbbells: shoulders ---
    ("Standing Dumbbell Shoulder Press", "Shoulders", "Dumbbell", 2.0),
    ("Arnold Press", "Shoulders", "Dumbbell", 2.0),
    ("Dumbbell Front Raise", "Shoulders", "Dumbbell", 1.0),
    ("Bent-Over Dumbbell Rear Delt Fly", "Shoulders", "Dumbbell", 1.0),
    # --- Dumbbells: arms ---
    ("Alternating Dumbbell Curl", "Biceps", "Dumbbell", 1.0),
    ("Concentration Curl", "Biceps", "Dumbbell", 1.0),
    ("Zottman Curl", "Biceps", "Dumbbell", 1.0),
    ("Cross-Body Hammer Curl", "Biceps", "Dumbbell", 1.0),
    ("Overhead Dumbbell Triceps Extension", "Triceps", "Dumbbell", 2.0),
    ("Dumbbell Skull Crusher", "Triceps", "Dumbbell", 1.0),
    ("Dumbbell Triceps Kickback", "Triceps", "Dumbbell", 1.0),
    ("Close-Grip Dumbbell Press", "Triceps", "Dumbbell", 2.0),
    ("Reverse Wrist Curl", "Forearms", "Dumbbell", 1.0),
    # --- Dumbbells: legs, glutes, calves, core ---
    ("Dumbbell Reverse Lunge", "Quads", "Dumbbell", 2.0),
    ("Dumbbell Split Squat", "Quads", "Dumbbell", 2.0),
    ("Dumbbell Step-Up", "Quads", "Dumbbell", 2.0),
    ("Dumbbell Sumo Squat", "Quads", "Dumbbell", 2.0),
    ("Dumbbell Romanian Deadlift", "Hamstrings", "Dumbbell", 2.0),
    ("Single-Leg Dumbbell Romanian Deadlift", "Hamstrings", "Dumbbell", 2.0),
    ("Dumbbell Hip Thrust", "Glutes", "Dumbbell", 2.0),
    ("Dumbbell Standing Calf Raise", "Calves", "Dumbbell", 2.0),
    ("Single-Leg Dumbbell Calf Raise", "Calves", "Dumbbell", 2.0),
    ("Dumbbell Side Bend", "Core", "Dumbbell", 2.0),
]

# Library names that were renamed for clarity; applied to existing databases on startup.
RENAMES: dict[str, str] = {"Preacher Curl": "Machine Preacher Curl"}

# (exercise, sets, rep_min, rep_max, rest_seconds)
Row = tuple[str, int, int, int, int]

TEMPLATES: dict[str, dict] = {
    "Upper / Lower (4 days)": {
        "blurb": "Each muscle twice a week. A balanced default for a cut, because recovery stays manageable.",
        "routines": {
            "Upper A": [
                ("Barbell Bench Press", 3, 5, 8, 150), ("Barbell Row", 3, 6, 10, 120),
                ("Overhead Press", 3, 6, 10, 120), ("Lat Pulldown", 3, 8, 12, 90),
                ("Dumbbell Curl", 2, 8, 12, 60), ("Triceps Pushdown", 2, 8, 12, 60),
            ],
            "Lower A": [
                ("Back Squat", 3, 5, 8, 180), ("Romanian Deadlift", 3, 6, 10, 150),
                ("Leg Press", 2, 8, 12, 120), ("Lying Leg Curl", 2, 8, 12, 90),
                ("Standing Calf Raise", 3, 8, 12, 60), ("Cable Crunch", 2, 10, 15, 60),
            ],
            "Upper B": [
                ("Incline Dumbbell Press", 3, 6, 10, 120), ("Chest-Supported Row", 3, 8, 12, 90),
                ("Seated Dumbbell Shoulder Press", 3, 8, 12, 90), ("Pull-up", 3, 5, 10, 120),
                ("Dumbbell Lateral Raise", 3, 10, 15, 60), ("Overhead Cable Triceps Extension", 2, 10, 15, 60),
                ("Hammer Curl", 2, 8, 12, 60),
            ],
            "Lower B": [
                ("Deadlift", 3, 3, 6, 180), ("Hack Squat", 3, 6, 10, 120),
                ("Bulgarian Split Squat", 2, 8, 12, 90), ("Seated Leg Curl", 3, 8, 12, 90),
                ("Seated Calf Raise", 3, 10, 15, 60), ("Hanging Leg Raise", 2, 8, 15, 60),
            ],
        },
    },
    "Push / Pull / Legs (3 days)": {
        "blurb": "Run it once a week on 3 days, or twice for a 6-day split.",
        "routines": {
            "Push": [
                ("Barbell Bench Press", 3, 5, 8, 150), ("Overhead Press", 3, 6, 10, 120),
                ("Incline Dumbbell Press", 3, 8, 12, 90), ("Dumbbell Lateral Raise", 3, 10, 15, 60),
                ("Triceps Pushdown", 3, 8, 12, 60),
            ],
            "Pull": [
                ("Pull-up", 3, 5, 10, 120), ("Barbell Row", 3, 6, 10, 120),
                ("Seated Cable Row", 3, 8, 12, 90), ("Face Pull", 3, 12, 15, 60),
                ("Barbell Curl", 3, 8, 12, 60),
            ],
            "Legs": [
                ("Back Squat", 3, 5, 8, 180), ("Romanian Deadlift", 3, 6, 10, 150),
                ("Leg Press", 3, 8, 12, 120), ("Lying Leg Curl", 3, 8, 12, 90),
                ("Standing Calf Raise", 4, 8, 12, 60),
            ],
        },
    },
    "Full body (3 days)": {
        "blurb": "Alternate A / B / A, then B / A / B. Efficient if you can only train 3 days.",
        "routines": {
            "Full body A": [
                ("Back Squat", 3, 5, 8, 180), ("Barbell Bench Press", 3, 5, 8, 150),
                ("Barbell Row", 3, 6, 10, 120), ("Dumbbell Lateral Raise", 2, 10, 15, 60),
                ("Cable Crunch", 2, 10, 15, 60),
            ],
            "Full body B": [
                ("Deadlift", 3, 3, 6, 180), ("Overhead Press", 3, 6, 10, 120),
                ("Lat Pulldown", 3, 8, 12, 90), ("Leg Press", 2, 8, 12, 120),
                ("Dumbbell Curl", 2, 8, 12, 60), ("Triceps Pushdown", 2, 8, 12, 60),
            ],
        },
    },
}
