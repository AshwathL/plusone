"""Username/password login helpers: salted password hashes, signed expiring session tokens, rate limiting.

Standard library only. Run ``uv run python -m plusone.auth`` to generate the secrets block
(your password is typed into your own terminal and never stored in plain text).
"""

from __future__ import annotations

import base64
import getpass
import hashlib
import hmac
import secrets
import time

ITERATIONS = 600_000
SESSION_SECONDS = 6 * 60 * 60
COOKIE_NAME = "plusone_session"


def _b64(data: bytes) -> str:
    return base64.b64encode(data).decode()


def hash_password(password: str, iterations: int = ITERATIONS, salt: bytes | None = None) -> str:
    salt = salt or secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, iterations)
    return f"pbkdf2_sha256${iterations}${_b64(salt)}${_b64(digest)}"


def verify_password(password: str, stored: str) -> bool:
    try:
        algo, iterations, salt_b64, digest_b64 = stored.split("$")
        if algo != "pbkdf2_sha256":
            return False
        expected = base64.b64decode(digest_b64)
        actual = hashlib.pbkdf2_hmac("sha256", password.encode(), base64.b64decode(salt_b64), int(iterations))
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(actual, expected)


def signing_key(stored_hash: str, explicit_secret: str | None = None) -> bytes:
    """Key for session tokens. Changing the password (or secret) signs everyone out."""
    return hashlib.sha256(f"{explicit_secret or ''}|{stored_hash}".encode()).digest()


def make_token(username: str, key: bytes, now: float | None = None, ttl: int = SESSION_SECONDS) -> str:
    exp = int((now if now is not None else time.time()) + ttl)
    sig = hmac.new(key, f"{username}|{exp}".encode(), hashlib.sha256).hexdigest()
    return f"{exp}.{sig}"


def verify_token(token: str | None, username: str, key: bytes, now: float | None = None) -> int | None:
    """Return the expiry timestamp if the token is genuine and unexpired, else None."""
    if not token or "." not in token:
        return None
    exp_s, _, sig = token.partition(".")
    if not exp_s.isdigit():
        return None
    expected = hmac.new(key, f"{username}|{exp_s}".encode(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(sig, expected):
        return None
    exp = int(exp_s)
    return exp if exp > (now if now is not None else time.time()) else None


def encode_cookie(username: str, token: str) -> str:
    """Cookie value: the username in hex (so any username is cookie-safe), then the signed token."""
    return f"{username.encode().hex()}.{token}"


def decode_cookie(value: str | None) -> tuple[str, str] | None:
    """(username, token) from a cookie made by ``encode_cookie``; None for anything else."""
    if not value or value.count(".") != 2:
        return None
    hex_name, _, token = value.partition(".")
    try:
        return bytes.fromhex(hex_name).decode(), token
    except ValueError:
        return None


class LoginLimiter:
    """Lock the login for ``window`` seconds after ``max_attempts`` failures within that window."""

    def __init__(self, max_attempts: int = 5, window: int = 15 * 60) -> None:
        self.max_attempts = max_attempts
        self.window = window
        self._failures: list[float] = []

    def locked_for(self, now: float | None = None) -> int:
        now = now if now is not None else time.time()
        self._failures = [t for t in self._failures if now - t < self.window]
        if len(self._failures) >= self.max_attempts:
            return int(self.window - (now - self._failures[0])) + 1
        return 0

    def record_failure(self, now: float | None = None) -> None:
        self._failures.append(now if now is not None else time.time())

    def reset(self) -> None:
        self._failures.clear()


NEEDS_TERMINAL = (
    "This needs a real terminal so you can type your password hidden.\n"
    "Open PowerShell or Windows Terminal, then run:\n"
    "  cd D:\\Temp-ash\\onemorep\n"
    "  uv run python -m plusone.auth"
)


def main() -> None:
    try:
        print("PlusOne login setup. Nothing here is sent anywhere; paste the output into your secrets.\n")
        username = input("Username: ").strip()
        password = getpass.getpass("Password (hidden): ")
        if len(password) < 10:
            raise SystemExit("Use at least 10 characters.")
        if password != getpass.getpass("Repeat password: "):
            raise SystemExit("Passwords didn't match.")
    except (EOFError, KeyboardInterrupt):
        # No keyboard attached (for example a tool that runs commands without a terminal).
        raise SystemExit("\n\n" + NEEDS_TERMINAL) from None
    print("\n# --- add to .streamlit/secrets.toml (local) or the host's Secrets box ---")
    print(f'auth_username = "{username}"')
    print(f'auth_password_hash = "{hash_password(password)}"')
    print(f'auth_secret = "{secrets.token_urlsafe(32)}"')


if __name__ == "__main__":
    main()
