"""Tests for cargo profile definitions and JSON loading."""

import json
from pathlib import Path

from app.core.intelligence.cargo_profiles import (
    DEFAULT_PROFILES,
    CargoProfile,
    CargoProfileManager,
)


def test_all_five_cargo_types_have_profiles():
    manager = CargoProfileManager(data_dir=Path("nonexistent-dir"))
    profiles = manager.list_profiles()
    types = {p.cargo_type for p in profiles}
    assert {"vaccine", "biologics", "dairy", "produce", "frozen"} <= types


def test_vaccine_profile_matches_who_guidance():
    manager = CargoProfileManager(data_dir=Path("nonexistent-dir"))
    vaccine = manager.get_profile("vaccine")
    assert vaccine.min_temp == 2.0
    assert vaccine.max_temp == 8.0
    assert vaccine.max_excursion_time == 3600
    assert vaccine.freeze_threshold == 2.0


def test_biologics_stricter_than_vaccine():
    manager = CargoProfileManager(data_dir=Path("nonexistent-dir"))
    biologics = manager.get_profile("biologics")
    vaccine = manager.get_profile("vaccine")
    assert biologics.max_excursion_time < vaccine.max_excursion_time


def test_profile_range_and_freeze_helpers():
    profile = CargoProfile(
        cargo_type="test",
        min_temp=2.0,
        max_temp=8.0,
        max_excursion_time=3600,
        freeze_threshold=2.0,
    )
    assert profile.is_within_range(4.0)
    assert profile.is_within_range(2.0)
    assert profile.is_within_range(8.0)
    assert not profile.is_within_range(1.9)
    assert not profile.is_within_range(8.1)
    assert profile.is_freeze_excursion(1.0)
    assert not profile.is_freeze_excursion(2.5)


def test_unknown_cargo_raises_or_returns_none():
    manager = CargoProfileManager(data_dir=Path("nonexistent-dir"))
    try:
        manager.get_profile("moon-cheese")
        raised = False
    except KeyError:
        raised = True
    assert raised
    assert manager.try_get_profile("moon-cheese") is None


def test_json_file_overrides_defaults(tmp_path):
    override = {
        "dairy": {
            "min_temp": 1.0,
            "max_temp": 5.0,
            "max_excursion_time": 999,
            "freeze_threshold": -1.0,
        }
    }
    (tmp_path / "cargo_profiles.json").write_text(json.dumps(override), encoding="utf-8")
    manager = CargoProfileManager(data_dir=tmp_path)
    dairy = manager.get_profile("dairy")
    assert dairy.min_temp == 1.0
    assert dairy.max_temp == 5.0
    assert dairy.max_excursion_time == 999
    assert dairy.freeze_threshold == -1.0
    # Untouched profiles keep built-in defaults.
    assert manager.get_profile("vaccine").min_temp == DEFAULT_PROFILES["vaccine"].min_temp


def test_malformed_json_falls_back_to_defaults(tmp_path):
    (tmp_path / "cargo_profiles.json").write_text("{not json", encoding="utf-8")
    manager = CargoProfileManager(data_dir=tmp_path)
    assert manager.get_profile("vaccine") == DEFAULT_PROFILES["vaccine"]


def test_repo_data_file_loads():
    """The shipped data/cargo_profiles.json must load without error."""
    manager = CargoProfileManager()
    # Repo file defines vaccine/produce/frozen; all must be usable.
    for cargo_type in ("vaccine", "produce", "frozen"):
        profile = manager.get_profile(cargo_type)
        assert profile.min_temp < profile.max_temp