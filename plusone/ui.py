"""Shared Streamlit helpers: units, local date, passcode gate, profile dialog."""

from __future__ import annotations

import hmac
import os
from dataclasses import dataclass
from datetime import date, datetime
from zoneinfo import ZoneInfo

import streamlit as st

from plusone import calc, store

KG_PER_LB = 0.45359237


@dataclass(frozen=True)
class Units:
    system: str = "kg"

    @property
    def label(self) -> str:
        return self.system

    def disp(self, kg: float) -> float:
        return kg if self.system == "kg" else kg / KG_PER_LB

    def to_kg(self, value: float) -> float:
        return value if self.system == "kg" else value * KG_PER_LB

    def fmt(self, kg: float, digits: int = 1) -> str:
        return f"{round(self.disp(kg), digits):g} {self.label}"

    def num(self, kg: float, digits: int = 1) -> str:
        return f"{round(self.disp(kg), digits):g}"

    def step(self, increment_kg: float) -> float:
        """Natural weight-input step for an exercise's smallest jump."""
        if self.system == "kg":
            return float(increment_kg) if increment_kg > 0 else 2.5
        return max(2.5, round(increment_kg / KG_PER_LB / 2.5) * 2.5)


def get_units(settings: dict | None = None) -> Units:
    s = settings or store.get_settings()
    return Units(s["units"])


def today() -> date:
    tz = st.context.timezone or "UTC"
    try:
        return datetime.now(ZoneInfo(tz)).date()
    except Exception:
        return datetime.now().date()


def fmt_day(d) -> str:
    return d.strftime("%a %d %b") if hasattr(d, "strftime") else str(d)


def _passcode() -> str | None:
    code = os.environ.get("PLUSONE_PASSCODE")
    if code:
        return code
    try:
        return st.secrets.get("passcode")
    except Exception:
        return None


def gate() -> None:
    """Optional lightweight passcode: active only if PLUSONE_PASSCODE / secrets['passcode'] is set."""
    code = _passcode()
    if not code or st.session_state.get("authed"):
        return
    st.logo("assets/logo.svg", icon_image="assets/icon.svg")
    st.title("PlusOne", icon=":material/lock:")
    with st.form("login", border=False):
        entered = st.text_input("Passcode", type="password")
        ok = st.form_submit_button("Unlock", type="primary", icon=":material/lock_open:")
    if ok:
        if hmac.compare_digest(entered.encode(), str(code).encode()):
            st.session_state.authed = True
            st.rerun()
        st.error("That passcode isn't right.", icon=":material/error:")
    st.stop()


@st.dialog("Your profile")
def profile_dialog() -> None:
    s = store.get_settings()
    cm_per_in = 2.54
    with st.form("profile_form", border=False):
        units = st.segmented_control("Units", ["kg", "lb"], default=s["units"], required=True, key="pf_units")
        sex = st.segmented_control(
            "Sex (used by the body-fat and calorie equations)", ["male", "female"], default=s["sex"] or None,
            format_func=str.title, key="pf_sex",
        )
        default_birth = date.fromisoformat(s["birthdate"]) if s["birthdate"] else date(1995, 1, 1)
        birth = st.date_input("Birth date", value=default_birth, min_value=date(1940, 1, 1), max_value=today(), key="pf_birth")
        if units == "kg":
            height_cm = st.number_input("Height (cm)", 100.0, 230.0, float(s["height_cm"] or 175.0), step=1.0, key="pf_h_cm")
        else:
            height_in = st.number_input("Height (in)", 40.0, 90.0, round((s["height_cm"] or 175.0) / cm_per_in, 1), step=0.5, key="pf_h_in")
            height_cm = height_in * cm_per_in
        neat = st.selectbox(
            "Daily activity outside the gym", list(calc.NEAT_LEVELS), index=list(calc.NEAT_LEVELS).index(s["neat"]),
            format_func=lambda k: calc.NEAT_LEVELS[k][0], key="pf_neat",
        )
        c1, c2 = st.columns(2, wrap=False)
        sessions = c1.number_input("Lifting days / week", 0, 7, int(s["sessions_per_week"]), key="pf_sessions")
        minutes = c2.number_input("Minutes / session", 15, 180, int(s["session_minutes"]), step=5, key="pf_minutes")
        cardio = st.number_input("Cardio minutes / week", 0, 600, int(s["cardio_minutes_per_week"]), step=10, key="pf_cardio")
        saved = st.form_submit_button("Save profile", type="primary", icon=":material/check:", width="stretch")
    if saved:
        if not sex:
            st.error("Pick male or female so the equations use the right coefficients.", icon=":material/error:")
            return
        store.set_settings(
            units=units, sex=sex, birthdate=birth.isoformat(), height_cm=round(float(height_cm), 1), neat=neat,
            sessions_per_week=int(sessions), session_minutes=int(minutes), cardio_minutes_per_week=int(cardio),
        )
        st.rerun()
