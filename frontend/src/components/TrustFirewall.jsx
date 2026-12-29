import React, { useMemo } from "react";

const dimensions = [
  ["authenticity", "Authenticity", 30],
  ["integrity", "Integrity", 40],
  ["plausibility", "Plausibility", 20],
  ["freshness", "Freshness", 10],
];

function numericValue(value) {
  if (typeof value === "number") return value;
  if (typeof value?.points === "number") return value.points;
  if (typeof value?.score === "number") return value.score;
  return null;
}

function getComponentScore(reading, key, trust) {
  const explicit = reading?.trust_components?.[key] ??
    reading?.trust_breakdown?.[key] ??
    trust?.dimensions?.[key] ??
    reading?.[`${key}_score`];
  return numericValue(explicit);
}

export function TrustFirewall({ reading, readings, risk }) {
  const assessment = useMemo(() => {
    if (!reading) return { scores: {}, impossibleWithValidSignature: false };
    const trust = risk?.trust;
    const previous = readings.length > 1 ? readings[readings.length - 2] : null;
    const seconds = previous
      ? Math.max(0, (new Date(reading.timestamp) - new Date(previous.timestamp)) / 1000)
      : 0;
    const temperatureDelta = previous
      ? Math.abs(Number(reading.temperature) - Number(previous.temperature))
      : 0;
    const localPhysicsContradiction = Boolean(
      previous &&
      seconds > 0 &&
      reading.compressor_status === "working" &&
      reading.door_state === "closed" &&
      temperatureDelta > Math.max(2, (seconds / 60) * 6),
    );
    const physicallyImpossible = localPhysicsContradiction ||
      trust?.factors?.physics_consistent === false;
    const hmacValue = reading.hmac_valid ??
      reading.signature_valid ??
      reading.verification?.hmac_valid ??
      trust?.factors?.hmac_valid;
    const hmacValid = typeof hmacValue === "boolean" ? hmacValue : null;
    const scores = {};
    for (const [key] of dimensions) {
      scores[key] = getComponentScore(reading, key, trust);
    }
    if (scores.integrity === null && previous && Number.isFinite(reading.sequence_number)) {
      scores.integrity = reading.sequence_number > previous.sequence_number ? 40 : 0;
    }
    if (scores.plausibility === null && previous) scores.plausibility = physicallyImpossible ? 0 : 20;
    if (scores.freshness === null && reading.timestamp) {
      const age = Math.max(0, Date.now() - new Date(reading.timestamp).getTime());
      scores.freshness = age <= 30000 ? 10 : age <= 120000 ? 5 : 0;
    }
    if (scores.authenticity === null && hmacValid !== null) {
      scores.authenticity = hmacValid ? 30 : 0;
    }
    const componentValues = dimensions.map(([key]) => scores[key]);
    const allKnown = componentValues.every((v) => typeof v === "number");
    const derivedTotal = allKnown ? componentValues.reduce((sum, v) => sum + v, 0) : null;
    const displayScore = typeof trust?.score === "number"
      ? trust.score
      : derivedTotal ?? reading?.trust_score ?? null;
    return {
      scores,
      displayScore,
      physicallyImpossible,
      hmacValid,
      impossibleWithValidSignature: physicallyImpossible && hmacValid,
    };
  }, [reading, readings, risk]);

  return (
    <article className={`panel trust-panel ${assessment.impossibleWithValidSignature ? "trust-warning" : ""}`}>
      <div className="panel-heading">
        <div><p className="eyebrow">TELEMETRY VERIFICATION</p><h2>Trust firewall</h2></div>
        <span className="trust-total">{assessment.displayScore ?? "--"}<small> / 100</small></span>
      </div>
      <p className="muted-copy">Component scores are shown only when supplied or derivable from readings.</p>
      <div className="trust-components">
        {dimensions.map(([key, label, maximum]) => {
          const value = assessment.scores[key];
          const hasValue = typeof value === "number" && Number.isFinite(value);
          const ratio = hasValue ? Math.max(0, Math.min(1, value / maximum)) : 0;
          return (
            <div className="trust-component" key={key}>
              <div><span>{label}</span><strong>{hasValue ? `${value} / ${maximum}` : "--"}</strong></div>
              <div className="trust-track"><i style={{ width: `${ratio * 100}%` }} /></div>
            </div>
          );
        })}
      </div>
      {assessment.impossibleWithValidSignature && (
        <div className="firewall-warning" role="alert">
          <strong>VALID HMAC · PHYSICALLY IMPOSSIBLE READING</strong>
          <span>Signature authenticity does not make this thermal reading plausible.</span>
        </div>
      )}
      {!assessment.impossibleWithValidSignature && assessment.physicallyImpossible && (
        <div className="firewall-warning" role="status">
          <strong>PHYSICAL PLAUSIBILITY CHECK FAILED</strong>
          <span>Unable to confirm a valid HMAC for this reading.</span>
        </div>
      )}
      {reading && <p className="signature-state">HMAC verification: {assessment.hmacValid ? "VALID" : reading.signature ? "UNVERIFIED" : "--"}</p>}
    </article>
  );
}
