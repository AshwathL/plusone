# PlusOne

Progressive-overload workout tracker + body-composition and macro planner, built with Streamlit and `uv`.

- **Train**: start a routine, log sets (prefilled from last time), see "add weight" targets and a rest timer.
- **Routines**: build, reorder and edit routines, exercises, set counts, rep ranges and weight jumps.
- **Progress**: estimated 1RM trends, rep records, volume, sets per muscle, editable history.
- **Body**: weight + skinfold caliper entry (Jackson–Pollock 7/3-site, Durnin–Womersley) → body fat, fat/lean mass, trend.
- **Plan**: TDEE (estimated or observed from your own data) and weekly calorie/macro targets for cut → lean bulk.
- **Evidence**: sources behind every number.

## Run locally

```bash
uv sync
uv run streamlit run streamlit_app.py
```

Data is stored in `data/plusone.db` (SQLite). Tests: `uv run pytest`.

## Configuration

| Setting | How | Purpose |
| --- | --- | --- |
| `DATABASE_URL` env var or `database_url` secret | `postgresql://user:pass@host/db` | Use Postgres instead of the local SQLite file (needed on hosts with a temporary disk). |
| `PLUSONE_PASSCODE` env var or `passcode` secret | any string | Require a passcode before the app opens. |

Secrets go in `.streamlit/secrets.toml` locally (git-ignored) or the host's secrets UI.

## Deploy (Streamlit Community Cloud)

1. Push this folder to a GitHub repo.
2. Create a free Postgres (for example Neon or Supabase) and copy its connection string.
3. In Streamlit Community Cloud, create an app from the repo with entry point `streamlit_app.py`.
4. In *Advanced settings → Secrets* add:
   ```toml
   database_url = "postgresql://..."
   passcode = "choose-something"
   ```
