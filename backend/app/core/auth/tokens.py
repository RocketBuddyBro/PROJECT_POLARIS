"""Zero-dependency HS256 JWT-compatible access tokens.

JWT-compatible shape (``header.payload.signature``, base64url, HMAC-SHA256)
implemented with the standard library only (``hmac`` / ``hashlib`` /
``base64`` / ``json``), per the project constraint of no new dependencies.

The tokens are verifiable by any standard HS256 JWT verifier: the
signature is computed over the exact ``header.payload`` bytes contained
in the token, so third-party libraries can validate them without knowing
our canonical-JSON encoding detail.
"""

import base64
import hashlib
import hmac
import json
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Optional, Tuple


class TokenError(Exception):
    """Raised when a token is malformed, expired, or fails verification."""


def _b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(value: str) -> bytes:
    padding = "=" * (-len(value) % 4)
    return base64.urlsafe_b64decode(value + padding)


def _segment(obj: Dict[str, Any]) -> str:
    return _b64url_encode(
        json.dumps(obj, separators=(",", ":"), sort_keys=True).encode("utf-8")
    )


def _sign(signing_input: bytes, secret_key: str) -> str:
    digest = hmac.new(
        secret_key.encode("utf-8"), signing_input, hashlib.sha256
    ).digest()
    return _b64url_encode(digest)


def create_access_token(
    subject: str,
    role: str,
    secret_key: str,
    ttl_seconds: int,
    issuer: str = "polaris",
    now: Optional[datetime] = None,
) -> Tuple[str, int]:
    """Create an HS256 JWT-compatible access token.

    Returns ``(token, expires_in_seconds)``.
    """
    now = now or datetime.now(timezone.utc)
    header = {"alg": "HS256", "typ": "JWT"}
    payload = {
        "sub": subject,
        "role": role,
        "iss": issuer,
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(seconds=ttl_seconds)).timestamp()),
    }
    signing_input = f"{_segment(header)}.{_segment(payload)}".encode("utf-8")
    token = f"{signing_input.decode('ascii')}.{_sign(signing_input, secret_key)}"
    return token, int(ttl_seconds)


def decode_access_token(
    token: str,
    secret_key: str,
    now: Optional[datetime] = None,
) -> Dict[str, Any]:
    """Verify and decode an access token.

    Raises :class:`TokenError` when the token is malformed, signed with
    the wrong key, uses an unsupported algorithm, or is expired.
    """
    if not isinstance(token, str):
        raise TokenError("Token must be a string")

    parts = token.split(".")
    if len(parts) != 3:
        raise TokenError("Malformed token: expected header.payload.signature")
    header_b64, payload_b64, signature_b64 = parts

    # Constant-time signature comparison over the exact token bytes.
    signing_input = f"{header_b64}.{payload_b64}".encode("utf-8")
    expected = _sign(signing_input, secret_key)
    if not hmac.compare_digest(expected, signature_b64):
        raise TokenError("Invalid token signature")

    try:
        header = json.loads(_b64url_decode(header_b64))
        payload = json.loads(_b64url_decode(payload_b64))
    except (ValueError, TypeError):
        raise TokenError("Malformed token: undecodable segments")

    if not isinstance(header, dict) or header.get("alg") != "HS256":
        raise TokenError("Unsupported token algorithm (HS256 required)")
    if not isinstance(payload, dict):
        raise TokenError("Malformed token: payload is not an object")

    now = now or datetime.now(timezone.utc)
    expires_at = payload.get("exp")
    if not isinstance(expires_at, (int, float)):
        raise TokenError("Malformed token: missing expiration")
    if now.timestamp() > expires_at:
        raise TokenError("Token expired")

    return payload
