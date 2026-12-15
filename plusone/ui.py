"""Shared Streamlit helpers: units, local date, login gate, profile dialog."""

from __future__ import annotations

import hmac
import os
import time
from dataclasses import dataclass
from datetime import date, datetime
from zoneinfo import ZoneInfo

import streamlit as st

from plusone import auth, calc, store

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


def _config(secret_name: str, env_name: str) -> str | None:
    value = os.environ.get(env_name)
    if value:
        return value
    try:
        found = st.secrets.get(secret_name)
    except Exception:  # no secrets file configured
        return None
    return str(found) if found else None


def auth_configured() -> bool:
    return bool(_config("auth_username", "PLUSONE_USERNAME") and _config("auth_password_hash", "PLUSONE_PASSWORD_HASH"))


@st.cache_resource
def _limiter() -> auth.LoginLimiter:
    return auth.LoginLimiter()


def _cookie_js(token: str | None) -> str:
    """Script that stores (or, with None, clears) the signed session cookie in the browser."""
    value, age = (token, auth.SESSION_SECONDS) if token else ("", 0)
    assert all(c.isalnum() or c in ".-_" for c in value)  # tokens are digits, '.', hex
    return (
        f"<script>document.cookie = '{auth.COOKIE_NAME}={value}; max-age={age}; path=/; SameSite=Lax'"
        " + (location.protocol === 'https:' ? '; Secure' : '');</script>"
    )


def sign_out() -> None:
    st.session_state.auth_exp = 0
    st.session_state.logged_out = True  # ignore the still-present cookie until the page reloads
    st.session_state.pending_cookie = ""


def gate() -> None:
    """Username + password login that stays valid for 6 hours (also across page reloads).

    Active only when ``auth_username`` and ``auth_password_hash`` are configured (secrets or env vars).
    """
    username = _config("auth_username", "PLUSONE_USERNAME")
    stored_hash = _config("auth_password_hash", "PLUSONE_PASSWORD_HASH")
    if not username or not stored_hash:
        return
    key = auth.signing_key(stored_hash, _config("auth_secret", "PLUSONE_AUTH_SECRET"))
    state = st.session_state

    pending = state.pop("pending_cookie", None)  # "" means clear the cookie, a token means set it
    if pending is not None:
        st.html(_cookie_js(pending or None), unsafe_allow_javascript=True)

    if state.get("auth_exp", 0) > time.time():
        return
    if not state.get("logged_out"):
        exp = auth.verify_token(st.context.cookies.get(auth.COOKIE_NAME), username, key)
        if exp:
            state.auth_exp = exp
            return

    st.logo("assets/logo.svg", icon_image="assets/icon.svg")
    st.title("PlusOne", icon=":material/lock:")
    st.caption("Sign in to continue. You'll stay signed in for 6 hours.")
    limiter = _limiter()
    locked = limiter.locked_for()
    with st.form("login", border=False):
        entered_user = st.text_input("Username", autocomplete="username", key="login_user")
        entered_pass = st.text_input("Password", type="password", autocomplete="current-password", key="login_pass")
        submitted = st.form_submit_button("Sign in", type="primary", icon=":material/login:", width="stretch", disabled=locked > 0)
    if locked:
        st.error(f"Too many attempts. Try again in {locked // 60 + 1} min.", icon=":material/timer:")
    elif submitted:
        # Always run the password hash so timing doesn't reveal whether the username was right.
        pass_ok = auth.verify_password(entered_pass, stored_hash)
        user_ok = hmac.compare_digest(entered_user.encode(), username.encode())
        if pass_ok and user_ok:
            limiter.reset()
            token = auth.make_token(username, key)
            state.auth_exp = auth.verify_token(token, username, key)
            state.logged_out = False
            state.pending_cookie = token
            st.rerun()
        limiter.record_failure()
        st.error("Wrong username or password.", icon=":material/error:")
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
