"""Phase 4: auth/RBAC tests — zero-dep HS256 tokens, PBKDF2 users,
role enforcement on control endpoints (demo-safe flag semantics)."""

from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from app.config import settings
from app.core.auth.tokens import TokenError, create_access_token, decode_access_token
from app.core.auth.users import (
    authenticate,
    get_user,
    has_role,
    hash_password,
    verify_password,
)
from app.main import app

SECRET = settings.jwt_secret


def _token(role: str = "operator", username: str = "tester", ttl: int = 3600) -> str:
    token, _ = create_access_token(
        subject=username, role=role, secret_key=SECRET, ttl_seconds=ttl
    )
    return token


def _auth(role: str = "operator") -> dict:
    return {"Authorization": f"Bearer {_token(role=role)}"}


# ----------------------------------------------------------------------
# Tokens (stdlib HS256, JWT-compatible)
# ----------------------------------------------------------------------
def test_token_round_trip():
    now = datetime(2026, 12, 28, 12, 0, 0, tzinfo=timezone.utc)
    token, expires_in = create_access_token(
        subject="operator", role="operator", secret_key=SECRET,
        ttl_seconds=600, now=now,
    )
    assert expires_in == 600
    assert token.count(".") == 2

    payload = decode_access_token(token, SECRET, now=now + timedelta(seconds=1))
    assert payload["sub"] == "operator"
    assert payload["role"] == "operator"
    assert payload["iss"] == "polaris"


def test_token_expiry_enforced():
    now = datetime(2026, 12, 28, 12, 0, 0, tzinfo=timezone.utc)
    token, _ = create_access_token(
        subject="viewer", role="viewer", secret_key=SECRET, ttl_seconds=60, now=now
    )
    # Still valid inside the window...
    assert decode_access_token(token, SECRET, now=now + timedelta(seconds=59))["sub"] == "viewer"
    # ...expired afterwards.
    with pytest.raises(TokenError, match="expired"):
        decode_access_token(token, SECRET, now=now + timedelta(seconds=61))


def test_token_signature_tamper_rejected():
    token = _token()
    header, payload, signature = token.split(".")
    flipped = ("A" if signature[0] != "A" else "B") + signature[1:]
    with pytest.raises(TokenError, match="signature"):
        decode_access_token(f"{header}.{payload}.{flipped}", SECRET)


def test_token_payload_tamper_rejected():
    """Escalating the role in the payload must break the signature."""
    import base64
    import json

    token = _token(role="viewer")
    header, payload_b64, signature = token.split(".")
    raw = base64.urlsafe_b64decode(payload_b64 + "==")
    payload = json.loads(raw)
    payload["role"] = "admin"
    forged_payload = base64.urlsafe_b64encode(
        json.dumps(payload, separators=(",", ":"), sort_keys=True).encode()
    ).rstrip(b"=").decode()
    with pytest.raises(TokenError, match="signature"):
        decode_access_token(f"{header}.{forged_payload}.{signature}", SECRET)


def test_token_wrong_secret_rejected():
    token = _token()
    with pytest.raises(TokenError, match="signature"):
        decode_access_token(token, "some-other-secret")


@pytest.mark.parametrize("bad", ["", "abc", "a.b", "a.b.c.d", "!!!.###.$$$"])
def test_malformed_tokens_rejected(bad):
    with pytest.raises(TokenError):
        decode_access_token(bad, SECRET)


# ----------------------------------------------------------------------
# Users / PBKDF2
# ----------------------------------------------------------------------
def test_pbkdf2_hash_and_verify():
    stored = hash_password("s3cret!")
    assert stored.startswith("pbkdf2_sha256$")
    assert verify_password("s3cret!", stored)
    assert not verify_password("wrong", stored)
    assert not verify_password("s3cret!", "garbage")
    # Salted: two hashes of the same password differ.
    assert hash_password("s3cret!") != stored


def test_demo_users_exist_and_authenticate():
    assert set(get_user(name).role for name in ("viewer", "operator", "admin")) == {
        "viewer", "operator", "admin",
    }
    user = authenticate("operator", "demo-operator")
    assert user is not None and user.role == "operator"
    assert authenticate("operator", "wrong-password") is None
    assert authenticate("nobody", "demo-operator") is None


def test_role_hierarchy():
    assert has_role("admin", "operator")
    assert has_role("operator", "operator")
    assert has_role("operator", "viewer")
    assert not has_role("viewer", "operator")
    assert not has_role("viewer", "admin")
    assert not has_role("anonymous", "viewer")


# ----------------------------------------------------------------------
# Login / me endpoints
# ----------------------------------------------------------------------
def test_login_and_me(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "database_url", f"sqlite:///{tmp_path / 'auth.db'}")

    with TestClient(app) as client:
        # Success.
        response = client.post(
            "/api/auth/login",
            json={"username": "admin", "password": "demo-admin"},
        )
        assert response.status_code == 200
        body = response.json()
        assert body["token_type"] == "bearer"
        assert body["expires_in"] == settings.access_token_ttl_seconds
        assert body["user"] == {"username": "admin", "role": "admin"}

        # Token works on /me.
        me = client.get(
            "/api/auth/me",
            headers={"Authorization": f"Bearer {body['access_token']}"},
        )
        assert me.status_code == 200
        assert me.json()["username"] == "admin"
        assert me.json()["role"] == "admin"

        # Bad credentials → 401.
        assert client.post(
            "/api/auth/login", json={"username": "admin", "password": "nope"}
        ).status_code == 401
        # Unknown user → 401.
        assert client.post(
            "/api/auth/login", json={"username": "ghost", "password": "x"}
        ).status_code == 401
        # /me without token → 401.
        assert client.get("/api/auth/me").status_code == 401
        # /me with garbage token → 401.
        assert client.get(
            "/api/auth/me", headers={"Authorization": "Bearer garbage.token.here"}
        ).status_code == 401


# ----------------------------------------------------------------------
# Flag semantics: AUTH_ENABLED=false → everything stays open
# ----------------------------------------------------------------------
def test_control_endpoints_open_when_auth_disabled(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "database_url", f"sqlite:///{tmp_path / 'off.db'}")
    monkeypatch.setattr(settings, "auth_enabled", False)

    with TestClient(app) as client:
        response = client.post(
            "/api/simulation/start", params={"shipment_id": "VAC-CHN-BLR-001"}
        )
        assert response.status_code == 200
        assert client.post(
            "/api/simulation/stop", params={"shipment_id": "VAC-CHN-BLR-001"}
        ).status_code == 200


# ----------------------------------------------------------------------
# Flag semantics: AUTH_ENABLED=true → tokens + roles enforced
# ----------------------------------------------------------------------
def test_control_endpoints_enforced_when_auth_enabled(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "database_url", f"sqlite:///{tmp_path / 'on.db'}")
    monkeypatch.setattr(settings, "auth_enabled", True)

    with TestClient(app) as client:
        # Reads stay open.
        assert client.get("/api/shipments").status_code == 200
        assert client.get("/health").status_code == 200
        assert client.get("/api/simulation/scenarios").status_code == 200

        # Control endpoint without token → 401.
        response = client.post(
            "/api/simulation/start", params={"shipment_id": "VAC-CHN-BLR-001"}
        )
        assert response.status_code == 401
        assert response.json()["detail"]

        # Viewer role → 403 on operator endpoint.
        response = client.post(
            "/api/simulation/start",
            params={"shipment_id": "VAC-CHN-BLR-001"},
            headers=_auth("viewer"),
        )
        assert response.status_code == 403

        # Operator role → allowed.
        response = client.post(
            "/api/simulation/start",
            params={"shipment_id": "VAC-CHN-BLR-001"},
            headers=_auth("operator"),
        )
        assert response.status_code == 200

        # Admin can also operate.
        assert client.post(
            "/api/simulation/stop",
            params={"shipment_id": "VAC-CHN-BLR-001"},
            headers=_auth("admin"),
        ).status_code == 200

        # Shipment creation is an operator action.
        payload = {
            "shipment_id": "AUTH-001",
            "cargo_type": "dairy",
            "origin": {"lat": 12.97, "lon": 77.59},
            "destination": {"lat": 13.08, "lon": 80.27},
            "holdover_spec": {"min_temp": 0.0, "max_temp": 6.0, "max_excursion_time": 3600},
        }
        assert client.post("/api/shipments", json=payload).status_code == 401
        assert (
            client.post("/api/shipments", json=payload, headers=_auth("viewer")).status_code
            == 403
        )
        created = client.post("/api/shipments", json=payload, headers=_auth("operator"))
        assert created.status_code == 200
