"""Cold depot directory for Plan B diversions (Patch #7).

Loads candidate diversion facilities from ``data/cold_depots.json``
(read-only; the file is owned by the data workstream). Facilities whose
coordinates could not be verified (``latitude``/``longitude`` null) are
skipped — a diversion can only be anchored to numeric coordinates. When
the dataset yields no usable facility, the built-in corridor depots below
take over; every built-in entry is explicitly marked
``coordinate_status="approximate"`` so audit entries and map badges stay
honest about provenance.
"""

import json
import math
from pathlib import Path
from typing import Dict, List, Optional

from app.core.external.routing import haversine_km
from app.models.shipment import Location

# Built-in fallback: corridor depots for the two demo corridors (Chennai–
# Bengaluru and Mumbai–Delhi). Coordinates are city/industrial-area
# approximations — never facility-verified — hence the explicit
# "approximate" status on every entry.
_BUILTIN_CORRIDOR_DEPOTS: List[Dict] = [
    # Chennai–Bengaluru corridor
    {
        "name": "Sriperumbudur Cold Store",
        "city": "Sriperumbudur",
        "corridor": "chennai-bengaluru",
        "latitude": 12.9394,
        "longitude": 79.9448,
        "coordinate_status": "approximate",
    },
    {
        "name": "Hoskote Cold Depot",
        "city": "Hoskote",
        "corridor": "chennai-bengaluru",
        "latitude": 13.0707,
        "longitude": 77.7913,
        "coordinate_status": "approximate",
    },
    {
        "name": "Peenya Cold Depot",
        "city": "Bengaluru",
        "corridor": "chennai-bengaluru",
        "latitude": 13.0279,
        "longitude": 77.5197,
        "coordinate_status": "approximate",
    },
    # Mumbai–Delhi corridor
    {
        "name": "Wadala Cold Store",
        "city": "Mumbai",
        "corridor": "mumbai-delhi",
        "latitude": 19.0176,
        "longitude": 72.8562,
        "coordinate_status": "approximate",
    },
    {
        "name": "Indore Cold Depot",
        "city": "Indore",
        "corridor": "mumbai-delhi",
        "latitude": 22.7196,
        "longitude": 75.8577,
        "coordinate_status": "approximate",
    },
    {
        "name": "Bawana Cold Depot",
        "city": "Delhi",
        "corridor": "mumbai-delhi",
        "latitude": 28.8245,
        "longitude": 77.0413,
        "coordinate_status": "approximate",
    },
]


def _dataset_path() -> Optional[Path]:
    """Locate ``data/cold_depots.json`` by walking up from this module."""
    return next(
        (
            parent / "data" / "cold_depots.json"
            for parent in Path(__file__).resolve().parents
            if (parent / "data" / "cold_depots.json").exists()
        ),
        None,
    )


def _valid_coord(value) -> bool:
    """Numeric, finite, non-boolean coordinate check."""
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(value)
    )


def load_depots() -> List[Dict]:
    """Usable diversion depots: verified dataset facilities, else built-ins.

    Returns a list of dicts with ``name``, ``city``, ``latitude``,
    ``longitude`` and ``coordinate_status``. Never returns entries without
    numeric coordinates; never returns an empty list (the built-in set is
    the floor).
    """
    path = _dataset_path()
    facilities: List[Dict] = []
    if path is not None:
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            payload = {}
        for facility in payload.get("facilities") or []:
            if not isinstance(facility, dict):
                continue
            lat, lon = facility.get("latitude"), facility.get("longitude")
            if not _valid_coord(lat) or not _valid_coord(lon):
                # Unverified/missing coordinates cannot anchor a diversion.
                continue
            facilities.append(
                {
                    "name": facility.get("name") or "Cold depot",
                    "city": facility.get("city"),
                    "latitude": float(lat),
                    "longitude": float(lon),
                    "coordinate_status": facility.get("coordinate_status")
                    or "unverified",
                }
            )
    if facilities:
        return facilities
    # Defensive copies so callers cannot mutate the module-level fallback.
    return [dict(depot) for depot in _BUILTIN_CORRIDOR_DEPOTS]


def find_nearest_depot(depots: List[Dict], lat: float, lon: float) -> Optional[Dict]:
    """Depot with the smallest great-circle distance from ``(lat, lon)``."""
    anchor = Location(lat=lat, lon=lon)
    best: Optional[Dict] = None
    best_km = float("inf")
    for depot in depots:
        try:
            km = haversine_km(
                anchor, Location(lat=depot["latitude"], lon=depot["longitude"])
            )
        except (KeyError, TypeError, ValueError):
            continue
        if km < best_km:
            best, best_km = depot, km
    return best


def find_depot_by_name(depots: List[Dict], name: str) -> Optional[Dict]:
    """Case-insensitive exact-name lookup within the depot list."""
    target = str(name).strip().lower()
    if not target:
        return None
    return next(
        (
            depot
            for depot in depots
            if str(depot.get("name", "")).strip().lower() == target
        ),
        None,
    )
