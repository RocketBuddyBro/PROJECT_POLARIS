"""Plan B reroute request model (Patch #7 + Emergency Divert extension).

Body for ``POST /api/shipments/{shipment_id}/reroute``. Every field is
optional: an empty body diverts to the nearest cold depot.
"""

from typing import Literal, Optional

from pydantic import BaseModel, Field


class RerouteRequest(BaseModel):
    """Reroute intent for a live shipment."""

    target_type: Literal[
        "nearest_depot", "alternative_route", "restore_original"
    ] = Field(
        default="nearest_depot",
        description=(
            "'nearest_depot' diverts to a cold depot (Emergency Divert); "
            "'alternative_route' re-paths to the original destination over "
            "another road (Re-route); 'restore_original' returns the truck "
            "from its current position to the original destination"
        ),
    )
    depot_name: Optional[str] = Field(
        default=None,
        description=(
            "Specific depot name (nearest_depot only, case-insensitive); "
            "defaults to the depot nearest the truck's GPS position"
        ),
    )
    route_index: Optional[int] = Field(
        default=None,
        ge=0,
        description=(
            "Road selection for alternative_route: 0 = primary road, "
            "1..n = the n-th OSRM alternative from the current GPS position "
            "to the original destination. Ignored for other target types."
        ),
    )