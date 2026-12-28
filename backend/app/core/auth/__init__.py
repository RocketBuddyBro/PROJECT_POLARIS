"""Auth package (Phase 4): zero-dependency tokens, demo users, RBAC deps."""

from app.core.auth.dependencies import get_token_payload, require_role
from app.core.auth.tokens import TokenError, create_access_token, decode_access_token
from app.core.auth.users import (
    DEMO_USERS,
    ROLE_ADMIN,
    ROLE_OPERATOR,
    ROLE_RANK,
    ROLE_VIEWER,
    User,
    authenticate,
    get_user,
    has_role,
    hash_password,
    verify_password,
)

__all__ = [
    "DEMO_USERS",
    "ROLE_ADMIN",
    "ROLE_OPERATOR",
    "ROLE_RANK",
    "ROLE_VIEWER",
    "TokenError",
    "User",
    "authenticate",
    "create_access_token",
    "decode_access_token",
    "get_token_payload",
    "get_user",
    "has_role",
    "hash_password",
    "require_role",
    "verify_password",
]
