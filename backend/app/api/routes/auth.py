"""Authentication API routes (Phase 4).

- ``POST /api/auth/login`` — exchange demo credentials for an HS256
  JWT-compatible access token.
- ``GET /api/auth/me`` — identify the caller from a bearer token.

Token enforcement on control endpoints is governed by ``AUTH_ENABLED``
(default false → everything stays open, demo-safe).
"""

from typing import Any, Dict

from fastapi import APIRouter, HTTPException, Request, status
from pydantic import BaseModel

from app.config import settings
from app.core.auth.dependencies import get_token_payload
from app.core.auth.tokens import create_access_token
from app.core.auth.users import authenticate

router = APIRouter()


class LoginRequest(BaseModel):
    username: str
    password: str


class LoginResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int
    user: Dict[str, Any]


@router.post("/auth/login", response_model=LoginResponse)
async def login(body: LoginRequest):
    """Authenticate with demo credentials and receive an access token."""
    user = authenticate(body.username, body.password)
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid username or password",
            headers={"WWW-Authenticate": "Bearer"},
        )

    token, expires_in = create_access_token(
        subject=user.username,
        role=user.role,
        secret_key=settings.jwt_secret,
        ttl_seconds=settings.access_token_ttl_seconds,
    )
    return LoginResponse(
        access_token=token,
        expires_in=expires_in,
        user={"username": user.username, "role": user.role},
    )


@router.get("/auth/me")
async def me(request: Request):
    """Identify the caller from the bearer token (independent of the flag)."""
    payload = get_token_payload(request)
    if payload is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Valid bearer token required",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return {
        "username": payload.get("sub"),
        "role": payload.get("role"),
        "issuer": payload.get("iss"),
        "expires_at": payload.get("exp"),
        "auth_enabled": settings.auth_enabled,
    }
