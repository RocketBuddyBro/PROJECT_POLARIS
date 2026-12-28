"""Explainable trust scoring for telemetry.

Four dimensions, each with a fixed point budget:

- **Authenticity (30)** — HMAC-SHA256 signature valid.
- **Integrity (40)** — reading physically consistent (no physics
  contradictions).
- **Plausibility (20)** — statistically consistent with history (no
  outliers, no suspiciously perfect values).
- **Freshness (10)** — not a replay; timestamp current.

Conservative caps: a failed HMAC caps the total at 40 (untrusted), a
physics contradiction caps it at 75 (never "trusted"), and a detected
replay caps it at 40. Individual dimensions are ALWAYS reported — a
valid HMAC does not make a payload physically true, and vice versa.

Levels: ``trusted`` (≥80), ``suspicious`` (50–79), ``untrusted`` (<50).
"""

from dataclasses import dataclass, field
from typing import Dict, List, Optional

# Dimension budgets.
AUTHENTICITY_POINTS = 30
INTEGRITY_POINTS = 40
PLAUSIBILITY_POINTS = 20
FRESHNESS_POINTS = 10
TOTAL_POINTS = AUTHENTICITY_POINTS + INTEGRITY_POINTS + PLAUSIBILITY_POINTS + FRESHNESS_POINTS

# Conservative caps.
_CAP_INVALID_HMAC = 40
_CAP_PHYSICS_CONTRADICTION = 75
_CAP_SEVERE_CONTRADICTION = 49  # forces "untrusted" regardless of other scores
_CAP_REPLAY = 40

LEVEL_THRESHOLDS = (("trusted", 80), ("suspicious", 50))


@dataclass(frozen=True)
class DimensionScore:
    """Score for one trust dimension."""

    name: str
    points: float
    max_points: float
    passed: bool
    detail: str


@dataclass(frozen=True)
class TrustScore:
    """Explainable overall trust assessment."""

    score: int  # 0-100
    level: str  # "trusted" | "suspicious" | "untrusted"
    dimensions: Dict[str, DimensionScore]
    factors: Dict[str, bool]
    caps_applied: List[str]
    recommendation: str

    def to_dict(self) -> Dict[str, object]:
        return {
            "score": self.score,
            "level": self.level,
            "dimensions": {
                name: {
                    "points": dim.points,
                    "max_points": dim.max_points,
                    "passed": dim.passed,
                    "detail": dim.detail,
                }
                for name, dim in self.dimensions.items()
            },
            "factors": dict(self.factors),
            "caps_applied": list(self.caps_applied),
            "recommendation": self.recommendation,
        }


def _level_for(score: int) -> str:
    for level, threshold in LEVEL_THRESHOLDS:
        if score >= threshold:
            return level
    return "untrusted"


class TrustScorer:
    """Calculate explainable 0-100 trust scores."""

    def calculate_trust_score(
        self,
        hmac_valid: Optional[bool],
        physics_consistent: bool,
        historical_consistent: bool,
        fresh: bool,
        contradictions: Optional[List[str]] = None,
        has_signature: bool = True,
        severe_physics_contradiction: bool = False,
    ) -> TrustScore:
        """Score one reading across the four trust dimensions.

        Args:
            hmac_valid: True/False when a signature was checked; None when
                no signature exists on the payload.
            physics_consistent: physics cross-validation passed.
            historical_consistent: no statistical anomalies vs history.
            fresh: not a replay and timestamp current.
            contradictions: list of physics contradiction descriptions.
            has_signature: whether the payload carried a signature field.
            severe_physics_contradiction: a high-severity physics
                contradiction (deviation > 1.5× tolerance, i.e. a likely
                forgery rather than sensor noise). Caps the score below
                the "trusted"/"suspicious" bands — a valid HMAC can never
                rescue a physically false reading.
        """
        contradictions = contradictions or []
        dimensions: Dict[str, DimensionScore] = {}
        caps: List[str] = []

        # --- Authenticity (30) ---
        if hmac_valid is True:
            auth_points, auth_passed = float(AUTHENTICITY_POINTS), True
            auth_detail = "HMAC-SHA256 signature valid."
        elif hmac_valid is False:
            auth_points, auth_passed = 0.0, False
            auth_detail = "HMAC signature INVALID — payload origin not verified."
        else:
            auth_points, auth_passed = 0.0, False
            auth_detail = "No signature present — authenticity cannot be established."
        dimensions["authenticity"] = DimensionScore(
            "authenticity", auth_points, AUTHENTICITY_POINTS, auth_passed, auth_detail
        )

        # --- Integrity (40) ---
        if physics_consistent and not contradictions:
            int_points, int_passed = float(INTEGRITY_POINTS), True
            int_detail = "Physically consistent with thermal model expectations."
        else:
            # Deduct 20 per contradiction (max 40).
            int_points = max(0.0, INTEGRITY_POINTS - 20.0 * len(contradictions))
            int_passed = False
            int_detail = (
                f"{len(contradictions)} physics contradiction(s): "
                + "; ".join(contradictions[:3])
                if contradictions
                else "Physics cross-validation failed."
            )
        dimensions["integrity"] = DimensionScore(
            "integrity", int_points, INTEGRITY_POINTS, int_passed, int_detail
        )

        # --- Plausibility (20) ---
        if historical_consistent:
            plaus_points, plaus_passed = float(PLAUSIBILITY_POINTS), True
            plaus_detail = "Statistically consistent with recent history."
        else:
            plaus_points, plaus_passed = 0.0, False
            plaus_detail = "Inconsistent with history (outlier or implausible pattern)."
        dimensions["plausibility"] = DimensionScore(
            "plausibility", plaus_points, PLAUSIBILITY_POINTS, plaus_passed, plaus_detail
        )

        # --- Freshness (10) ---
        if fresh:
            fresh_points, fresh_passed = float(FRESHNESS_POINTS), True
            fresh_detail = "Message is fresh (not a replay, current timestamp)."
        else:
            fresh_points, fresh_passed = 0.0, False
            fresh_detail = "Replay detected or stale timestamp."
        dimensions["freshness"] = DimensionScore(
            "freshness", fresh_points, FRESHNESS_POINTS, fresh_passed, fresh_detail
        )

        # --- Total with conservative caps ---
        raw = sum(d.points for d in dimensions.values())
        score = int(round(raw))

        if hmac_valid is False:
            score = min(score, _CAP_INVALID_HMAC)
            caps.append(f"invalid HMAC caps score at {_CAP_INVALID_HMAC}")
        if has_signature is False and hmac_valid is None:
            score = min(score, _CAP_INVALID_HMAC)
            caps.append(f"missing signature caps score at {_CAP_INVALID_HMAC}")
        if contradictions or not physics_consistent:
            score = min(score, _CAP_PHYSICS_CONTRADICTION)
            caps.append(f"physics contradiction caps score at {_CAP_PHYSICS_CONTRADICTION}")
        if severe_physics_contradiction:
            # A valid HMAC can never rescue a physically false reading:
            # high-severity contradiction forces the score below "suspicious".
            score = min(score, _CAP_SEVERE_CONTRADICTION)
            caps.append(
                f"severe physics contradiction caps score at {_CAP_SEVERE_CONTRADICTION}"
            )
        if not fresh:
            score = min(score, _CAP_REPLAY)
            caps.append(f"replay/stale caps score at {_CAP_REPLAY}")

        score = max(0, min(TOTAL_POINTS, score))
        level = _level_for(score)

        factors = {
            "hmac_valid": bool(hmac_valid) if hmac_valid is not None else False,
            "has_signature": has_signature,
            "physics_consistent": physics_consistent and not contradictions,
            "historical_consistent": historical_consistent,
            "fresh": fresh,
        }

        recommendation = self._recommendation(level, factors, caps)

        return TrustScore(
            score=score,
            level=level,
            dimensions=dimensions,
            factors=factors,
            caps_applied=caps,
            recommendation=recommendation,
        )

    @staticmethod
    def _recommendation(level: str, factors: Dict[str, bool], caps: List[str]) -> str:
        if level == "trusted":
            return "Reading accepted; no action required."
        if level == "suspicious":
            if not factors["hmac_valid"]:
                return "Quarantine reading: signature invalid or missing. Verify sender key."
            if not factors["physics_consistent"]:
                return (
                    "Quarantine reading: physically inconsistent despite other checks. "
                    "Inspect sensor and cross-check with adjacent sensors."
                )
            if not factors["fresh"]:
                return "Discard reading: replay or stale timestamp detected."
            return "Review reading: mixed trust signals."
        # untrusted
        problems = []
        if not factors["hmac_valid"]:
            problems.append("invalid/missing HMAC")
        if not factors["physics_consistent"]:
            problems.append("physics contradictions")
        if not factors["fresh"]:
            problems.append("replay/stale")
        if not factors["historical_consistent"]:
            problems.append("historical inconsistency")
        return (
            "REJECT reading: untrusted (" + ", ".join(problems) + "). "
            "Do not use for spoilage decisions; escalate to operator."
        )