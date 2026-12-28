"""Health check endpoint."""

from datetime import datetime

from fastapi import APIRouter, Request

router = APIRouter()


@router.get("/health")
async def health_check(request: Request):
    """Health check endpoint.

    Base fields are stable; Phase 4 adds best-effort operational detail
    (uptime, offline-queue depth, per-shipment telemetry age) that never
    causes the health check itself to fail.
    """
    payload = {
        "status": "healthy",
        "timestamp": datetime.utcnow().isoformat(),
        "version": "0.1.0",
    }

    runtime = getattr(request.app.state, "runtime", None)
    if runtime is not None:
        try:
            payload["uptime_seconds"] = round(
                (datetime.utcnow() - runtime.started_at).total_seconds(), 1
            )
            payload["queue_depth"] = runtime.store.queue_depth()
            payload["active_simulations"] = len(runtime.engine.simulations)

            # Per-shipment age of the newest persisted reading (seconds).
            shipments = runtime.store.list_shipments()
            if len(shipments) <= 20:
                now = datetime.utcnow()
                ages: dict = {}
                for shipment in shipments:
                    shipment_id = shipment["shipment_id"]
                    readings = runtime.store.list_readings(shipment_id, limit=1)
                    if readings and readings[0].get("timestamp"):
                        newest = datetime.fromisoformat(readings[0]["timestamp"])
                        ages[shipment_id] = round(
                            (now - newest).total_seconds(), 1
                        )
                    else:
                        ages[shipment_id] = None
                payload["last_telemetry_age_seconds"] = ages
        except Exception:
            # Health must never fail because of observability extras.
            pass

    return payload
