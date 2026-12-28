"""HMAC-SHA256 telemetry signing.

Signs and verifies sensor reading payloads over a canonical JSON
representation so that signatures are deterministic regardless of dict
ordering. Uses ``hmac.compare_digest`` for constant-time comparison.

NOTE: a valid signature proves the message came from a holder of the
signing key — it does NOT prove the payload is physically true. That is
what physics cross-validation and trust scoring are for.
"""

import hashlib
import hmac
import json
from typing import Any, Dict

from app.config import settings

# Fields excluded from the signed payload (metadata added after signing).
_EXCLUDED_FIELDS = {"signature"}


def _canonical(data: Dict[str, Any]) -> str:
    """Canonical JSON string: sorted keys, compact separators, str fallback."""
    payload = {k: v for k, v in data.items() if k not in _EXCLUDED_FIELDS}
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)


class TelemetrySigner:
    """HMAC-SHA256 signer/verifier for telemetry payloads."""

    def __init__(
        self,
        secret_key: str | None = None,
        algorithm: str | None = None,
    ) -> None:
        self._secret = (secret_key or settings.hmac_secret).encode("utf-8")
        algo = (algorithm or settings.hmac_algorithm).lower()
        if algo not in ("sha256", "sha384", "sha512", "sha1"):
            raise ValueError(f"Unsupported HMAC algorithm: {algorithm}")
        self._algo = algo
        self._hasher = {
            "sha256": hashlib.sha256,
            "sha384": hashlib.sha384,
            "sha512": hashlib.sha512,
            "sha1": hashlib.sha1,
        }[algo]

    def canonical_string(self, data: Dict[str, Any]) -> str:
        """Expose the canonical form (useful for debugging/tests)."""
        return _canonical(data)

    def sign_telemetry(self, data: Dict[str, Any]) -> str:
        """Return the hex HMAC signature for a telemetry payload."""
        message = _canonical(data).encode("utf-8")
        return hmac.new(self._secret, message, self._hasher).hexdigest()

    def verify_telemetry(self, data: Dict[str, Any], signature: str) -> bool:
        """Constant-time verification of a payload signature."""
        if not signature or not isinstance(signature, str):
            return False
        expected = self.sign_telemetry(data)
        return hmac.compare_digest(expected, signature.strip().lower())