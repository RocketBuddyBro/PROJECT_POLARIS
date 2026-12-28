"""Outbound webhook notifications (Discord & Telegram) for critical alerts.

All secrets come strictly from environment variables (``.env``):
- ``DISCORD_WEBHOOK_URL``
- ``TELEGRAM_BOT_TOKEN`` + ``TELEGRAM_CHAT_ID``

Design guarantees:
- Zero new dependencies (reuses ``httpx.AsyncClient``).
- Silent no-op when unconfigured.
- Never raises or blocks telemetry if the remote service fails.
- Per-``(shipment_id, alert_type)`` cooldown prevents alert storms.
"""

import logging
import time
from typing import Dict, Optional, Tuple

import httpx

from app.config import settings
from app.models.alert import Alert, AlertType

logger = logging.getLogger(__name__)

_NOTIFIABLE_TYPES = {
    AlertType.TAMPER_DETECTED,
    AlertType.EQUIPMENT_FAILURE,
}


def format_alert_message(alert: Alert) -> str:
    """Build a compact, human-readable alert string for phone notifications."""
    label = alert.type.value.replace("_", " ").upper()
    lines = [
        f"🚨 **POLARIS [{alert.severity.value.upper()}] {label}**",
        f"Shipment: `{alert.shipment_id}`",
        f"Message: {alert.message}",
    ]
    evidence = alert.evidence or {}
    if "trust_score" in evidence:
        lines.append(f"Trust score: `{evidence['trust_score']}/100`")
    if "hmac_valid" in evidence:
        lines.append(f"HMAC valid: `{evidence['hmac_valid']}`")
    return "\n".join(lines)


class WebhookNotifier:
    """Best-effort Discord / Telegram alert dispatcher with cooldown."""

    def __init__(
        self,
        discord_webhook_url: Optional[str] = None,
        telegram_bot_token: Optional[str] = None,
        telegram_chat_id: Optional[str] = None,
        cooldown_seconds: Optional[int] = None,
        timeout_seconds: Optional[float] = None,
        transport: Optional[httpx.AsyncBaseTransport] = None,
    ) -> None:
        self.discord_webhook_url = (
            discord_webhook_url
            if discord_webhook_url is not None
            else settings.discord_webhook_url
        ) or None
        self.telegram_bot_token = (
            telegram_bot_token
            if telegram_bot_token is not None
            else settings.telegram_bot_token
        ) or None
        self.telegram_chat_id = (
            telegram_chat_id
            if telegram_chat_id is not None
            else settings.telegram_chat_id
        ) or None
        self.cooldown_seconds = (
            cooldown_seconds
            if cooldown_seconds is not None
            else settings.webhook_cooldown_seconds
        )
        self.timeout_seconds = (
            timeout_seconds
            if timeout_seconds is not None
            else settings.webhook_timeout_seconds
        )
        self._transport = transport
        self._last_sent: Dict[Tuple[str, str], float] = {}

    @property
    def is_configured(self) -> bool:
        return bool(
            self.discord_webhook_url
            or (self.telegram_bot_token and self.telegram_chat_id)
        )

    def should_notify(self, alert: Alert, now: Optional[float] = None) -> bool:
        if not self.is_configured:
            return False
        if alert.type not in _NOTIFIABLE_TYPES:
            return False
        key = (alert.shipment_id, alert.type.value)
        ts = now if now is not None else time.monotonic()
        last = self._last_sent.get(key)
        if last is not None and (ts - last) < self.cooldown_seconds:
            return False
        return True

    async def notify(self, alert: Alert, now: Optional[float] = None) -> Dict[str, bool]:
        """Dispatch alert to configured webhooks. Never raises."""
        results: Dict[str, bool] = {"discord": False, "telegram": False}
        if not self.should_notify(alert, now=now):
            return results

        text = format_alert_message(alert)
        ts = now if now is not None else time.monotonic()
        key = (alert.shipment_id, alert.type.value)

        async with httpx.AsyncClient(
            timeout=self.timeout_seconds, transport=self._transport
        ) as client:
            if self.discord_webhook_url:
                try:
                    resp = await client.post(
                        self.discord_webhook_url, json={"content": text}
                    )
                    results["discord"] = 200 <= resp.status_code < 300
                except Exception as exc:  # pragma: no cover - defensive log
                    logger.warning("Discord webhook dispatch failed: %s", exc)

            if self.telegram_bot_token and self.telegram_chat_id:
                url = f"https://api.telegram.org/bot{self.telegram_bot_token}/sendMessage"
                plain = text.replace("**", "").replace("`", "")
                try:
                    resp = await client.post(
                        url,
                        json={"chat_id": self.telegram_chat_id, "text": plain},
                    )
                    results["telegram"] = 200 <= resp.status_code < 300
                except Exception as exc:  # pragma: no cover - defensive log
                    logger.warning("Telegram webhook dispatch failed: %s", exc)

        if results["discord"] or results["telegram"]:
            self._last_sent[key] = ts
        return results
