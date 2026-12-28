"""Tests for explainable trust scoring."""

import pytest

from app.core.security.trust import (
    AUTHENTICITY_POINTS,
    FRESHNESS_POINTS,
    INTEGRITY_POINTS,
    PLAUSIBILITY_POINTS,
    TrustScorer,
)


@pytest.fixture()
def scorer():
    return TrustScorer()


def test_perfect_reading_is_trusted(scorer):
    result = scorer.calculate_trust_score(
        hmac_valid=True,
        physics_consistent=True,
        historical_consistent=True,
        fresh=True,
    )
    assert result.score == 100
    assert result.level == "trusted"
    assert result.caps_applied == []
    assert result.dimensions["authenticity"].points == AUTHENTICITY_POINTS
    assert result.dimensions["integrity"].points == INTEGRITY_POINTS
    assert result.dimensions["plausibility"].points == PLAUSIBILITY_POINTS
    assert result.dimensions["freshness"].points == FRESHNESS_POINTS


def test_dimension_budgets_sum_to_100(scorer):
    assert AUTHENTICITY_POINTS + INTEGRITY_POINTS + PLAUSIBILITY_POINTS + FRESHNESS_POINTS == 100


def test_invalid_hmac_caps_at_40_untrusted(scorer):
    result = scorer.calculate_trust_score(
        hmac_valid=False,
        physics_consistent=True,
        historical_consistent=True,
        fresh=True,
    )
    assert result.score <= 40
    assert result.level == "untrusted"
    assert any("HMAC" in cap for cap in result.caps_applied)


def test_missing_signature_caps_score(scorer):
    result = scorer.calculate_trust_score(
        hmac_valid=None,
        physics_consistent=True,
        historical_consistent=True,
        fresh=True,
        has_signature=False,
    )
    assert result.score <= 40
    assert result.level == "untrusted"


def test_physics_contradiction_caps_at_75(scorer):
    result = scorer.calculate_trust_score(
        hmac_valid=True,
        physics_consistent=False,
        historical_consistent=True,
        fresh=True,
        contradictions=["Temperature deviation 8.0°C from prediction"],
    )
    assert result.score <= 75
    assert result.level != "trusted"
    assert any("physics" in cap for cap in result.caps_applied)


def test_severe_contradiction_forces_untrusted_even_with_valid_hmac(scorer):
    """The tamper-demo invariant: valid HMAC ≠ physical truth."""
    result = scorer.calculate_trust_score(
        hmac_valid=True,
        physics_consistent=False,
        historical_consistent=True,
        fresh=True,
        contradictions=["Temperature deviation 11.0°C from prediction"],
        severe_physics_contradiction=True,
    )
    assert result.score <= 49
    assert result.level == "untrusted"
    assert result.factors["hmac_valid"] is True  # dimension never concealed


def test_replay_caps_score(scorer):
    result = scorer.calculate_trust_score(
        hmac_valid=True,
        physics_consistent=True,
        historical_consistent=True,
        fresh=False,
    )
    assert result.score <= 40
    assert result.level == "untrusted"


def test_historical_inconsistency_costs_plausibility(scorer):
    result = scorer.calculate_trust_score(
        hmac_valid=True,
        physics_consistent=True,
        historical_consistent=False,
        fresh=True,
    )
    assert result.dimensions["plausibility"].points == 0
    assert result.score == 80  # 30 + 40 + 0 + 10
    assert result.level == "trusted"  # still above 80 threshold


def test_all_dimensions_always_reported(scorer):
    result = scorer.calculate_trust_score(
        hmac_valid=False,
        physics_consistent=False,
        historical_consistent=False,
        fresh=False,
        contradictions=["c1", "c2"],
    )
    assert set(result.dimensions.keys()) == {
        "authenticity",
        "integrity",
        "plausibility",
        "freshness",
    }
    for dim in result.dimensions.values():
        assert dim.max_points > 0
        assert dim.detail  # every dimension explains itself


def test_recommendation_cites_problem(scorer):
    result = scorer.calculate_trust_score(
        hmac_valid=False,
        physics_consistent=True,
        historical_consistent=True,
        fresh=True,
    )
    assert "HMAC" in result.recommendation or "signature" in result.recommendation


def test_to_dict_shape(scorer):
    result = scorer.calculate_trust_score(
        hmac_valid=True,
        physics_consistent=True,
        historical_consistent=True,
        fresh=True,
    )
    data = result.to_dict()
    assert data["score"] == 100
    assert data["level"] == "trusted"
    assert set(data["dimensions"].keys()) == {
        "authenticity",
        "integrity",
        "plausibility",
        "freshness",
    }
    assert data["factors"]["hmac_valid"] is True


def test_score_never_negative_or_above_100(scorer):
    worst = scorer.calculate_trust_score(
        hmac_valid=False,
        physics_consistent=False,
        historical_consistent=False,
        fresh=False,
        contradictions=["a", "b", "c"],
    )
    assert 0 <= worst.score <= 100