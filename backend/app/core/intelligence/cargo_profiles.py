"""Cargo-specific storage profiles for cold-chain intelligence.

Profiles define safe temperature bands and excursion budgets per cargo
type. Built-in defaults follow widely published guidance (WHO
Immunization in Practice for vaccines, USDA-style bands for produce);
``data/cargo_profiles.json`` (when present) overrides/extends them.
"""

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional


@dataclass(frozen=True)
class CargoProfile:
    """Storage requirements for one cargo type."""

    cargo_type: str
    min_temp: float
    max_temp: float
    max_excursion_time: int  # seconds allowed outside the safe band
    freeze_threshold: Optional[float] = None
    description: str = ""

    def is_within_range(self, temperature: float) -> bool:
        return self.min_temp <= temperature <= self.max_temp

    def is_freeze_excursion(self, temperature: float) -> bool:
        return self.freeze_threshold is not None and temperature < self.freeze_threshold


# Sensible built-in defaults (overridable via data/cargo_profiles.json).
DEFAULT_PROFILES: Dict[str, CargoProfile] = {
    "vaccine": CargoProfile(
        cargo_type="vaccine",
        min_temp=2.0,
        max_temp=8.0,
        max_excursion_time=3600,
        freeze_threshold=0.0,
        description="General refrigerated vaccine profile. Some vaccines have different storage requirements.",
    ),
    "biologics": CargoProfile(
        cargo_type="biologics",
        min_temp=2.0,
        max_temp=8.0,
        max_excursion_time=1800,
        freeze_threshold=0.0,
        description="Biologics: stricter excursion budget than general vaccines.",
    ),
    "dairy": CargoProfile(
        cargo_type="dairy",
        min_temp=2.0,
        max_temp=4.0,
        max_excursion_time=7200,
        freeze_threshold=0.0,
        description="Dairy: chill band, moderate excursion tolerance.",
    ),
    "produce": CargoProfile(
        cargo_type="produce",
        min_temp=4.0,
        max_temp=12.0,
        max_excursion_time=7200,
        freeze_threshold=0.0,
        description="Fresh produce: USDA-style storage band; chill-sensitive items vary.",
    ),
    "frozen": CargoProfile(
        cargo_type="frozen",
        min_temp=-25.0,
        max_temp=-18.0,
        max_excursion_time=1800,
        freeze_threshold=None,
        description="Frozen goods: deep-freeze band; thawing is the primary risk.",
    ),
}


class CargoProfileManager:
    """Loads cargo profiles from JSON with built-in fallback defaults."""

    def __init__(self, data_dir: Optional[Path] = None) -> None:
        self._profiles: Dict[str, CargoProfile] = dict(DEFAULT_PROFILES)
        self._load_overrides(data_dir)

    def _load_overrides(self, data_dir: Optional[Path]) -> None:
        """Merge ``cargo_profiles.json`` over the defaults, if present."""
        candidates = []
        if data_dir is not None:
            candidates.append(Path(data_dir) / "cargo_profiles.json")
        for parent in Path(__file__).resolve().parents:
            candidate = parent / "data" / "cargo_profiles.json"
            if candidate not in candidates:
                candidates.append(candidate)

        for path in candidates:
            if not path.exists():
                continue
            try:
                raw = json.loads(path.read_text(encoding="utf-8"))
            except (json.JSONDecodeError, OSError):
                continue
            if not isinstance(raw, dict):
                continue

            for cargo_type, values in raw.items():
                if not isinstance(values, dict):
                    continue
                default = DEFAULT_PROFILES.get(cargo_type)
                self._profiles[cargo_type] = CargoProfile(
                    cargo_type=cargo_type,
                    min_temp=float(values.get("min_temp", default.min_temp if default else 2.0)),
                    max_temp=float(values.get("max_temp", default.max_temp if default else 8.0)),
                    max_excursion_time=int(
                        values.get("max_excursion_time", default.max_excursion_time if default else 3600)
                    ),
                    freeze_threshold=(
                        float(values["freeze_threshold"])
                        if values.get("freeze_threshold") is not None
                        else (default.freeze_threshold if default else None)
                    ),
                    description=values.get("description", default.description if default else ""),
                )
            # First existing file wins; stops the parent-directory walk.
            break

    def get_profile(self, cargo_type: str) -> CargoProfile:
        """Return the profile for a cargo type (case-insensitive)."""
        key = str(cargo_type).lower()
        if key not in self._profiles:
            raise KeyError(f"No cargo profile defined for '{cargo_type}'")
        return self._profiles[key]

    def try_get_profile(self, cargo_type: str) -> Optional[CargoProfile]:
        try:
            return self.get_profile(cargo_type)
        except KeyError:
            return None

    def list_profiles(self) -> List[CargoProfile]:
        return list(self._profiles.values())