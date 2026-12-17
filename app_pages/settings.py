import io
import zipfile

import pandas as pd
import streamlit as st

from plusone import db, store, ui

settings = store.get_settings()


def persist(setting: str, widget_key: str, convert=None) -> None:
    value = st.session_state[widget_key]
    store.set_settings(**{setting: convert(value) if convert else value})


st.markdown("#### Preferences")
st.segmented_control(
    "Weight units", ["kg", "lb"], default=settings["units"], required=True, key="units_w",
    on_change=persist, args=("units", "units_w"),
    help="Everything is stored in kg, so you can switch back and forth without losing precision.",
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
    st.caption("You're signed in. Sessions last 6 hours, then ask for your password again.")
    st.button("Sign out", icon=":material/logout:", on_click=ui.sign_out)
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
        "that file is wiped whenever the app restarts or redeploys, so download a backup after each workout week "
        "and restore it below if that ever happens.",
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

st.markdown("#### About")
st.caption("PlusOne · progressive overload, body composition and macros in one place.")
