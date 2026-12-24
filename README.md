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

By default data is a SQLite file. Hosts like Streamlit Community Cloud can wipe their disk whenever the app restarts or
redeploys, so for a durable copy either **download a backup from Settings regularly** (and use *Restore from a backup*
to bring everything back) or point the app at a free hosted Postgres such as Supabase:

1. In Supabase create a project (the Free plan allows two active projects; a free project pauses after about a week of
   no activity, so open the app now and then).
2. *Connect* → **Session pooler** → copy the URI and put your database password in it. Use the pooler, not the direct
   connection: the direct host is IPv6-only and Streamlit Cloud can't reach it.
3. In the host's *Secrets* add one line, `database_url = "postgresql://postgres.<ref>:<password>@<pooler-host>:5432/postgres"`.
   The app creates its tables, turns on row-level security for them (so the project's public web API can't read your
   data) and uses that database from then on.
4. Several people on one app: the login in your Secrets is the **owner** and keeps the original tables. In
   *Settings → Account → People who can use this app* the owner adds a username and a temporary password for each
   person, who then signs in at the same link. Each person gets a private set of tables (a Postgres schema named
   `u_<username>`, or a separate SQLite file), so nobody sees anyone else's workouts, food or backups. Use the **Session
   pooler** string (port 5432); the transaction pooler can't keep the schema setting. Removing someone's access keeps
   their data. (`db_schema` in Secrets is only for putting the owner's own tables in a named schema.)
5. Move your existing data over: *Settings → Download backup* **before** adding the secret, then *Restore* after.

## Deploy on Streamlit Community Cloud

1. Create an empty **private** repo on your personal GitHub, then from this folder:
   ```bash
   git remote add origin git@github.com-personal:AshwathL/<repo>.git
   git push -u origin main
   ```
2. On share.streamlit.io choose *Create app* → that repo → main file `streamlit_app.py` → Python 3.13.
3. Under *Advanced settings → Secrets* paste the login block above.
