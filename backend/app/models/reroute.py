"""Plan B reroute request model (Patch #7).

Body for ``POST /api/shipments/{shipment_id}/reroute``. Every field is
optional: an empty body diverts to the nearest cold depot.
"""

from typing import Literal, Optional

from pydantic import BaseModel, Field


class RerouteRequest(BaseModel):
    """Reroute intent for a live shipment."""

    target_type: Literal["nearest_depot", "alternative_route"] = Field(
        default="nearest_depot",
        description=(
            "'nearest_depot' diverts to the closest cold depot; "
            "'alternative_route' re-paths to the original destination"
        ),
    )
    depot_name: Optional[str] = Field(
        default=None,
        description=(
            "Specific depot name (nearest_depot only, case-insensitive); "
            "defaults to the depot nearest the truck's GPS position"
        ),
    )
