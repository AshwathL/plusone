import sys

import streamlit as st

import bootguard

if "pytest" not in sys.modules:  # in tests the suite has already imported plusone itself
    bootguard.refresh_if_code_changed()  # must run before anything from plusone is imported

from plusone import db, food, ui  # noqa: E402

# No global page_title: each st.Page title becomes its own descriptive tab title.
st.set_page_config(page_icon="assets/icon.svg", layout="centered", initial_sidebar_state="collapsed")

ui.gate()


@st.cache_resource(show_spinner="Setting up your database…")
def prepare_database(scope: str | None) -> bool:
    """Create tables and seed the exercise and food libraries and starter dishes, once per person per server process."""
    db.engine_for(scope)
    food.sync_starter_recipes()
    return True


prepare_database(db.current_scope())
st.logo("assets/logo.svg", icon_image="assets/icon.svg")

page = st.navigation(
    {
        "": [
            st.Page(
                "app_pages/train.py", title="Train", icon=":material/fitness_center:", default=True,
                help="Start a workout, log sets with last-time targets, and let PlusOne tell you when to add weight.",
            ),
            st.Page(
                "app_pages/routines.py", title="Routines", icon=":material/format_list_numbered:",
                help="Build and reorder your routines and exercises, set target sets and rep ranges.",
            ),
            st.Page(
                "app_pages/progress.py", title="Progress", icon=":material/show_chart:",
                help="Strength trends, personal records, volume per muscle and workout history.",
            ),
            st.Page(
                "app_pages/food.py", title="Food", icon=":material/lunch_dining:",
                help="Log meals, recipes, water and steps; see calories eaten, burned and where your weight is heading.",
            ),
            st.Page(
                "app_pages/body.py", title="Body", icon=":material/monitor_weight:",
                help="Log weight and skinfold measurements; see body fat, lean mass and trends.",
            ),
            st.Page(
                "app_pages/plan.py", title="Plan", icon=":material/restaurant:",
                help="TDEE calculator and weekly calorie and macro targets for your current phase.",
            ),
        ],
        "More": [
            st.Page(
                "app_pages/settings.py", title="Settings", icon=":material/settings:",
                help="Units, rest timer default, data export and storage info.",
            ),
            st.Page(
                "app_pages/evidence.py", title="Evidence", icon=":material/menu_book:",
                help="The research and equations behind the macro, TDEE and body-fat numbers.",
            ),
        ],
    },
    position="top",
)

st.title(page.title, icon=page.icon)
page.run()
