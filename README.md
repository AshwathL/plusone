# PlusOne

Progressive-overload workout tracker + body-composition and macro planner, built with Streamlit and `uv`.

- **Train**: start a routine, log sets (prefilled from last time), see "add weight" targets and a rest timer.
- **Routines**: build, reorder and edit routines, exercises, set counts, rep ranges and weight jumps. The library has ~120 exercises (barbell, dumbbell, cable, machines incl. lat pulldown / iso-lateral / hack squat, Smith machine). Not in it? Type the name in the exercise box, pick a muscle and press add; it's saved for next time.
- **Food**: log meals from a starter list of Indian foods (approximate values), your own labels or recipes weighed by the gram; water, steps, calories burned and a weight projection.
- **Configurable**: edit, rename or delete any food or exercise (built-ins too), move logged food between meals and days, define your own meals, macro targets, maintenance calories, water and step goals.
- **Train**: shows today's goal (weight × reps) for every exercise, marks each set against the rep range, says what to do next time, and supports assisted machines (negative weight).
- **Progress**: estimated 1RM trends, rep records, volume, sets per muscle, editable history.
- **Body**: weight + skinfold caliper entry (Jackson–Pollock 7/3-site, Durnin–Womersley) → body fat, fat/lean mass, trend. A progress summary (fat vs lean change, strength change) and tape measurements.
- **Plan**: TDEE (estimated, or observed from your own data) and weekly calorie/macro targets for cut → lean bulk.
- **Evidence**: sources behind every number.

## Run locally

```bash
uv sync
uv run streamlit run streamlit_app.py
uv run pytest
```

Data lives in `data/plusone.db` (SQLite, no server needed).

## Login (username + password, 6-hour sessions)

Generate the secrets in your own terminal. Your password is typed hidden and only a salted hash is printed:

```bash
uv run python -m plusone.auth
```

Paste the three lines it prints into `.streamlit/secrets.toml` locally (git-ignored) or into the host's *Secrets* box:

```toml
auth_username = "..."
auth_password_hash = "pbkdf2_sha256$..."
auth_secret = "..."
```

You stay signed in for 6 hours (also across page reloads), then it asks again. Five wrong attempts lock the login for
15 minutes. Changing the password or `auth_secret` signs everyone out. If those secrets are missing the app is **open**,
which Settings warns about.

## Your data and backups

SQLite is a file, and hosts like Streamlit Community Cloud wipe their disk whenever the app restarts or redeploys.
**Download a backup from Settings regularly** and use *Restore from a backup* there to bring everything back.

## Deploy on Streamlit Community Cloud

1. Create an empty **private** repo on your personal GitHub, then from this folder:
   ```bash
   git remote add origin git@github.com-personal:AshwathL/<repo>.git
   git push -u origin main
   ```
2. On share.streamlit.io choose *Create app* → that repo → main file `streamlit_app.py` → Python 3.13.
3. Under *Advanced settings → Secrets* paste the login block above.
