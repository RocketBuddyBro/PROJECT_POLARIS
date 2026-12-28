"""Outbound notification adapters (Discord / Telegram webhooks)."""

from app.core.notifications.webhook import WebhookNotifier, format_alert_message

__all__ = ["WebhookNotifier", "format_alert_message"]
