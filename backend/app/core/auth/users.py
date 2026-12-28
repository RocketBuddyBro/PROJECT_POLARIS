"""Demo user directory with PBKDF2 password hashing (stdlib only).

Passwords are stored as ``pbkdf2_sha256$iterations$salt_hex$hash_hex``
and verified with ``hmac.compare_digest`` (constant-time). No external
hashing libraries are required — deliberately avoiding passlib/bcrypt
version quirks on Python 3.12+.

Demo credentials (documented for the demo script; NOT for production):

=================  ===============  ==========
username           password         role
=================  ===============  ==========
viewer             demo-viewer      viewer
operator           demo-operator    operator
admin              demo-admin       admin
=================  ===============  ==========
"""

import hashlib
import hmac
import os
from dataclasses import dataclass
from typing import Dict, Optional

ROLE_VIEWER = "viewer"
ROLE_OPERATOR = "operator"
ROLE_ADMIN = "admin"

# Higher rank wins; ``has_role`` compares ranks.
ROLE_RANK: Dict[str, int] = {
    ROLE_VIEWER: 1,
    ROLE_OPERATOR: 2,
    ROLE_ADMIN: 3,
}

_PBKDF2_ITERATIONS = 120_000
_PBKDF2_ALGORITHM = "pbkdf2_sha256"


@dataclass(frozen=True)
class User:
    """A directory user."""

    username: str
    role: str
    password_hash: str


def hash_password(password: str, iterations: int = _PBKDF2_ITERATIONS) -> str:
    """Hash a password with PBKDF2-HMAC-SHA256 and a random salt."""
    salt = os.urandom(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), salt, iterations
    )
    return f"{_PBKDF2_ALGORITHM}${iterations}${salt.hex()}${digest.hex()}"


def verify_password(password: str, password_hash: str) -> bool:
    """Constant-time verification against a stored hash."""
    try:
        algorithm, iterations, salt_hex, hash_hex = password_hash.split("$")
        if algorithm != _PBKDF2_ALGORITHM:
            return False
        digest = hashlib.pbkdf2_hmac(
            "sha256",
            password.encode("utf-8"),
            bytes.fromhex(salt_hex),
            int(iterations),
        )
        return hmac.compare_digest(digest.hex(), hash_hex)
    except (ValueError, AttributeError):
        return False


def _build_demo_users() -> Dict[str, User]:
    credentials = {
        ROLE_VIEWER: "demo-viewer",
        ROLE_OPERATOR: "demo-operator",
        ROLE_ADMIN: "demo-admin",
    }
    return {
        username: User(
            username=username,
            role=username,
            password_hash=hash_password(password),
        )
        for username, password in credentials.items()
    }


# Hashed once at import (3 × PBKDF2 ≈ 100 ms total; cached for the
# process lifetime).
DEMO_USERS: Dict[str, User] = _build_demo_users()


def get_user(username: str) -> Optional[User]:
    return DEMO_USERS.get(username)


def authenticate(username: str, password: str) -> Optional[User]:
    """Return the user when credentials match, else ``None``."""
    user = DEMO_USERS.get(username)
    if user is None:
        return None
    if not verify_password(password, user.password_hash):
        return None
    return user


def has_role(role: str, required_role: str) -> bool:
    """Whether ``role`` meets or exceeds ``required_role``."""
    return ROLE_RANK.get(role, 0) >= ROLE_RANK.get(required_role, 99)
