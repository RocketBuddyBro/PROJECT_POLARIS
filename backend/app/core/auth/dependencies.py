"""FastAPI dependencies for Phase 4 auth/RBAC.

``require_role`` is a dependency *factory*: control endpoints declare the
minimum role they need. When ``settings.auth_enabled`` is False (the
demo-safe default) the dependency is a pass-through, so existing clients
and tests never break; flipping ``AUTH_ENABLED=true`` enforces bearer
tokens + role hierarchy on exactly those endpoints. Read endpoints and
WebSockets stay open by design.
"""

from typing import Any, Dict, Optional

from fastapi import HTTPException, Request, status

from app.config import settings
from app.core.auth.tokens import TokenError, decode_access_token
from app.core.auth.users import has_role


def _extract_bearer_token(request: Request) -> Optional[str]:
    header = request.headers.get("Authorization", "")
    if header.lower().startswith("bearer "):
        return header[7:].strip() or None
    return None


def get_token_payload(request: Request) -> Optional[Dict[str, Any]]:
    """Decode the bearer token when present; ``None`` if missing/invalid."""
    token = _extract_bearer_token(request)
    if not token:
        return None
    try:
        return decode_access_token(token, settings.jwt_secret)
    except TokenError:
        return None


_UNAUTHORIZED = HTTPException(
    status_code=status.HTTP_401_UNAUTHORIZED,
    detail="Valid bearer token required",
    headers={"WWW-Authenticate": "Bearer"},
)


def require_role(min_role: str):
    """Dependency enforcing authentication + a minimum role.

    Pass-through while ``AUTH_ENABLED=false`` (returns a synthetic
    anonymous-admin payload so downstream code can log "who" acted).
    """

    def dependency(request: Request) -> Dict[str, Any]:
        if not settings.auth_enabled:
            return {"sub": "anonymous", "role": "admin", "auth_enabled": False}

        payload = get_token_payload(request)
        if payload is None:
            raise _UNAUTHORIZED

        role = payload.get("role", "")
        if not has_role(role, min_role):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"This action requires the '{min_role}' role or higher",
            )
        return payload

    return dependency
