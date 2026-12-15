import io
import zipfile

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
if st.button("Edit profile and activity", icon=":material/person:"):
    ui.profile_dialog()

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
        "Your data lives in a file on the machine running the app. If you host PlusOne on a service with a temporary disk "
        "(like Streamlit Community Cloud), point it at a Postgres database so nothing is lost on restart. See the README.",
        icon=":material/storage:", title="Where is my data?",
    )

st.markdown("#### About")
st.caption("PlusOne · progressive overload, body composition and macros in one place.")
