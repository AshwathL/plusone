import io
import zipfile

import pandas as pd
import streamlit as st

from plusone import accounts, auth, db, sheet_import, store, ui

settings = store.get_settings()


def persist(setting: str, widget_key: str, convert=None) -> None:
    value = st.session_state[widget_key]
    store.set_settings(**{setting: convert(value) if convert else value})


st.markdown("#### Preferences")
st.segmented_control(
    "Body weight units", ["kg", "lb"], default=settings["body_units"], required=True, key="body_units_w",
    on_change=persist, args=("body_units", "body_units_w"),
    help="Used for weigh-ins, trend, fat and lean mass and the plan. Kilograms also means centimetres for measurements.",
)
st.segmented_control(
    "Gym weight units", ["kg", "lb"], default=settings["units"], required=True, key="units_w",
    on_change=persist, args=("units", "units_w"),
    help="Used for the weights you lift. Everything is stored in kg, so you can switch back and forth without losing precision.",
)
st.number_input(
    "Default rest between sets (seconds)", 0, 600, int(settings["rest_default"]), step=15, key="rest_w",
    on_change=persist, args=("rest_default", "rest_w", int),
)
rules = {"above": "One rep past the top", "top": "At the top"}
st.segmented_control(
    "Add weight when every set reaches", list(rules), format_func=rules.get, default=settings["progress_rule"], required=True, key="rule_w",
    on_change=persist, args=("progress_rule", "rule_w"),
    help="With an 8–12 rep range, 'one rep past the top' asks for 13 reps on every set before the weight goes up; 'at the top' asks for 12.",
)
if st.button("Edit profile and activity", icon=":material/person:"):
    ui.profile_dialog()

if ui.auth_configured():
    st.markdown("#### Account")
    st.caption(f"Signed in as **{st.session_state.get('user', '')}**. Sessions last 6 hours, then ask for your password again.")
    st.button("Sign out", icon=":material/logout:", on_click=ui.sign_out)
    remembered = isinstance(st.context.cookies.get(auth.COOKIE_NAME), str)
    st.caption(
        ":material/check_circle: This device is set to remember your sign-in." if remembered else
        ":material/warning: This device hasn't sent a saved sign-in yet. Reload the page; if this stays, the browser or host is dropping the cookie."
    )
    if not ui.is_owner():
        with st.expander("Change my password", icon=":material/key:"):
            with st.form("pw_change", border=False, clear_on_submit=True):
                old_pw = st.text_input("Current password", type="password", autocomplete="current-password", key="pw_old")
                new_pw = st.text_input("New password (10+ characters)", type="password", autocomplete="new-password", key="pw_new")
                new_pw2 = st.text_input("New password again", type="password", autocomplete="new-password", key="pw_new2")
                changed = st.form_submit_button("Change password", icon=":material/check:")
            if changed:
                me = str(st.session_state.get("user", ""))
                if not accounts.verify_login(me, old_pw):
                    st.error("Your current password is wrong.", icon=":material/error:")
                elif new_pw != new_pw2:
                    st.error("The new passwords don't match.", icon=":material/error:")
                else:
                    try:
                        accounts.set_password(me, new_pw)
                        st.success("Password changed. Other devices will ask you to sign in again.", icon=":material/check_circle:")
                    except ValueError as e:
                        st.error(str(e), icon=":material/error:")
    else:
        with st.expander("People who can use this app", icon=":material/group:"):
            st.caption("Each person you add gets their own private workouts, food log and settings. You can't see their data and they can't see yours. "
                       "Type a temporary password here yourself, tell them, and ask them to change it under Settings → Account.")
            with st.form("user_add", border=False, clear_on_submit=True):
                new_name = st.text_input("Username", key="user_new_name", help="Lowercase letters, digits and underscores")
                new_pass = st.text_input("Temporary password (10+ characters)", type="password", autocomplete="new-password", key="user_new_pass")
                added = st.form_submit_button("Add person", icon=":material/person_add:")
            if added:
                try:
                    created = accounts.create_user(new_name, new_pass, str(st.session_state.get("user", "")))
                    st.success(f"Added {created}. They can sign in now.", icon=":material/check_circle:")
                except ValueError as e:
                    st.error(str(e), icon=":material/error:")
            people = accounts.list_users()
            if people.empty:
                st.caption("Nobody else yet.")
            else:
                st.dataframe(people.rename(columns={"username": "Person", "created_at": "Added"}), hide_index=True, width="stretch")
                who = st.selectbox("Manage", people["username"].tolist(), key="user_pick")
                with st.form("user_reset", border=False, clear_on_submit=True):
                    reset_pass = st.text_input("New temporary password for them", type="password", autocomplete="new-password", key="user_reset_pass")
                    reset = st.form_submit_button("Reset password", icon=":material/lock_reset:")
                if reset:
                    try:
                        accounts.set_password(who, reset_pass)
                        st.success(f"Password for {who} reset.", icon=":material/check_circle:")
                    except ValueError as e:
                        st.error(str(e), icon=":material/error:")
                if st.button(f"Remove {who}'s access", icon=":material/person_remove:", key="user_remove",
                             help="Their login stops working. Their data is kept, and returns if you add the same name again."):
                    accounts.remove_user(who)
                    st.rerun()
else:
    st.warning(
        "Anyone with the link can open this app. Set `auth_username` and `auth_password_hash` in your secrets "
        "(see the README) before sharing the URL.",
        icon=":material/lock_open:", title="Login is off",
    )

st.markdown("#### Your data")
tables = store.export_tables()
buffer = io.BytesIO()
with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as zf:
    for name, frame in tables.items():
        zf.writestr(f"{name}.csv", frame.to_csv(index=False))
st.download_button(
    "Download backup (CSV bundle)", buffer.getvalue(), file_name="plusone-backup.zip", mime="application/zip",
    icon=":material/download:", width="stretch",
)
n_sets = len(tables["sets"])
n_days = len(tables["body_log"])
st.caption(f"{n_sets:,} sets and {n_days:,} body entries stored in {db.backend_name()}.")

if db.backend_name().startswith("SQLite"):
    st.info(
        "Your data lives in a file next to the app. On a host with a temporary disk (such as Streamlit Community Cloud) "
        "that file can be wiped when the app restarts or redeploys, so download a backup after each workout week "
        "and restore it below if that ever happens. Adding a free Postgres database (see the README) keeps it safe.",
        icon=":material/storage:", title="Where is my data?",
    )

MAX_BACKUP_BYTES = 25 * 1024 * 1024
upload = st.file_uploader("Restore from a backup (.zip)", type="zip", key="restore_file", help="Use a file made by the download button above.")
if upload is not None:
    st.warning("Restoring replaces everything currently stored with the contents of this backup.", icon=":material/warning:")
    if st.button("Replace my data with this backup", type="primary", icon=":material/restore:"):
        try:
            if upload.size > MAX_BACKUP_BYTES:
                raise ValueError("That file is too large to be a PlusOne backup.")
            with zipfile.ZipFile(upload) as zf:
                found = {n.removesuffix(".csv"): pd.read_csv(zf.open(n)) for n in zf.namelist() if n in {f"{t}.csv" for t in store.TABLE_ORDER}}
            counts = store.import_tables(found)
        except (ValueError, zipfile.BadZipFile) as e:
            st.error(f"Couldn't restore: {e}", icon=":material/error:")
        else:
            st.success(f"Restored {counts.get('sets', 0):,} sets and {counts.get('body_log', 0):,} body entries.", icon=":material/check_circle:")

# --- import history ------------------------------------------------------- #
def load_preview(data: bytes) -> None:
    sheets = sheet_import.read_workbook(data)
    library, routines = store.import_context()
    lifts, body = sheet_import.parse_lifts(sheets, library, routines), sheet_import.parse_body(sheets)
    if lifts.empty and body.empty:
        raise ValueError("Couldn't find any workouts or weigh-ins in it. Each tab needs a Date column, then a weight and a Reps column per exercise.")
    st.session_state.imp_lifts, st.session_state.imp_body = lifts, body
    st.session_state.imp_gen = st.session_state.get("imp_gen", 0) + 1  # fresh dropdowns for a freshly loaded sheet
    st.session_state.imp_body_unit = sheet_import.guess_body_unit(body)


def fetch_preview() -> None:
    try:
        load_preview(sheet_import.fetch_google_sheet(st.session_state.imp_url))
    except ValueError as e:
        st.session_state.pop("imp_lifts", None)
        st.toast(str(e), icon=":material/error:")


def run_import(lifts: pd.DataFrame, body: pd.DataFrame) -> None:
    result = store.import_history(
        lifts, body, st.session_state.imp_lift_unit, st.session_state.imp_body_unit, st.session_state.get("imp_replace", False)
    )
    for key in ("imp_lifts", "imp_body"):
        st.session_state.pop(key, None)
    st.session_state.imp_result = result


with st.expander("Import history from a spreadsheet", icon=":material/upload_file:"):
    st.caption("Bring in past workouts and weigh-ins from a Google Sheet (shared as 'anyone with the link can view') or an .xlsx file. "
               "You'll see everything first and can fix or skip rows before anything is saved.")
    if result := st.session_state.pop("imp_result", None):
        st.success(
            f"Imported {result['workouts']} workouts ({result['sets']} sets), {result['weigh_ins']} weigh-ins, "
            f"{result['new_exercises']} new exercises and {result['new_routines']} new routines. "
            f"{result['skipped_workouts']} workouts were already there and were skipped"
            + (f"; {result['replaced']} earlier imported workouts were replaced." if result["replaced"] else "."), icon=":material/check_circle:",
        )
    st.text_input("Google Sheets link", key="imp_url", placeholder="https://docs.google.com/spreadsheets/d/…")
    st.button("Load from link", icon=":material/cloud_download:", key="imp_fetch", on_click=fetch_preview, disabled=not st.session_state.get("imp_url"))
    uploaded = st.file_uploader("…or upload an .xlsx", type="xlsx", key="imp_file")
    if uploaded is not None and st.button("Load file", icon=":material/upload_file:", key="imp_load_file"):
        try:
            load_preview(uploaded.getvalue())
        except ValueError as e:
            st.error(str(e), icon=":material/error:")

    lifts, body = st.session_state.get("imp_lifts"), st.session_state.get("imp_body")
    if lifts is not None and body is not None:
        st.segmented_control("Lift weights are in", ["lb", "kg"], default="lb", required=True, key="imp_lift_unit")
        if not lifts.empty:
            library, routine_map = store.import_context()
            choices = sheet_import.column_choices(lifts)
            st.markdown("**Match columns to exercises**")
            st.caption("Pick the exercise each sheet column belongs to. Ones already in that routine are listed first. "
                       "A name marked (new) will be added to your library.")
            mapping: dict[tuple[str, str], str] = {}
            for n, c in enumerate(choices.itertuples()):
                in_routine = routine_map.get(str(c.Routine).lower(), [])
                names = [*in_routine, *sorted(set(library) - set(in_routine))]
                if c.Exercise not in names:
                    names.insert(0, c.Exercise)
                mapping[(c.Routine, c._2)] = st.selectbox(
                    f"{c.Routine}: “{c._2}”", names, index=names.index(c.Exercise), key=f"imp_map_{st.session_state.get('imp_gen', 0)}_{n}",
                    format_func=lambda x, r=in_routine: x + (" (new)" if x not in library else " ✓ in routine" if x in r else ""),
                )
            lifts = sheet_import.apply_mapping(lifts, mapping)
            options = sorted(set(library) | set(lifts["Exercise"]))
            check = int((lifts["Note"] != "").sum())
            st.markdown(f"**Workouts:** {len(lifts)} entries over {lifts['Date'].nunique()} days" + (f", {check} to check (see Note)" if check else ""))
            edited_lifts = st.data_editor(
                lifts, key=f"imp_editor_{st.session_state.get('imp_gen', 0)}_{abs(hash(tuple(mapping.items())))}", hide_index=True, num_rows="fixed", column_order=sheet_import.COLUMNS,
                disabled=["Date", "Routine", "Sheet column", "Note"],
                column_config={
                    "Date": st.column_config.DateColumn(format="DD MMM YY"),
                    "Exercise": st.column_config.SelectboxColumn(options=options, required=True),
                    "Weight": st.column_config.NumberColumn(help="Assisted exercises are negative"),
                    "Reps": st.column_config.NumberColumn(min_value=1, step=1),
                },
                alt="Preview of workout rows to import: tick or untick, fix the exercise, weight and reps",
            )
        else:
            edited_lifts = lifts
        if not body.empty:
            st.segmented_control("Body weight in the sheet is in", ["kg", "lb"], default=st.session_state.imp_body_unit, required=True, key="imp_body_unit")
            st.markdown("**Weigh-ins** (an entry on the same date is replaced)")
            edited_body = st.data_editor(
                body, key="imp_body_editor", hide_index=True, num_rows="fixed", disabled=["Date"],
                column_config={"Date": st.column_config.DateColumn(format="DD MMM YY")},
                alt="Preview of weigh-ins to import",
            )
        else:
            edited_body = body
        st.checkbox("Replace workouts I imported earlier", key="imp_replace",
                    help="Use this to redo an import after fixing which exercise each column belongs to. Workouts you logged yourself are never touched.")
        st.button("Import ticked rows", type="primary", icon=":material/done_all:", key="imp_go", on_click=run_import, args=(edited_lifts, edited_body))

st.markdown("#### About")
st.caption("PlusOne · progressive overload, body composition and macros in one place.")
