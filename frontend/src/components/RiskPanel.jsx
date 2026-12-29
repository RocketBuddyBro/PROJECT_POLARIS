import React from "react";

function riskClass(level) {
  const normalized = String(level || "").toLowerCase();
  if (normalized.includes("high") || normalized.includes("critical")) return "risk-high";
  if (normalized.includes("elevated") || normalized.includes("medium") || normalized.includes("moderate")) return "risk-medium";
  if (normalized.includes("low")) return "risk-low";
  return "risk-unknown";
}

function factorLabel(factor) {
  if (typeof factor === "string") return factor;
  const detail = factor?.evidence?.reason ||
    factor?.evidence?.description ||
    factor?.evidence?.recommendation ||
    factor?.evidence?.anomalies?.[0]?.description ||
    factor?.evidence?.detail;
  const category = factor?.category || factor?.name || "Risk";
  const level = factor?.level || "";
  if (factor?.description) return factor.description;
  if (factor?.factor) return factor.factor;
  if (detail) return `${category}${level ? ` ${level}` : ""}: ${detail}`.trim();
  return `${category}${level ? ` ${level}` : ""} (no issues reported)`.trim();
}

function recommendationLabel(recommendation) {
  if (typeof recommendation === "string") return recommendation;
  return recommendation?.action || recommendation?.recommended_action || recommendation?.recommendation || recommendation?.description || recommendation?.title || "--";
}

export function RiskPanel({ risk, recommendations }) {
  const factors = Array.isArray(risk?.factors) ? risk.factors : [];

  return (
    <article className="panel risk-panel">
      <div className="panel-heading">
        <div><p className="eyebrow">DECISION SUPPORT</p><h2>Risk &amp; response</h2></div>
        {/* Audit #19: the badge escalates on the worst contributing factor
            while the score is a weighted composite — the tooltip keeps the
            two from reading as a contradiction on demo day. */}
        <span
          className={`risk-badge ${riskClass(risk?.level)}`}
          title="The badge reflects the worst contributing factor; the score is the weighted composite of all domains."
        >
          {String(risk?.level || "UNKNOWN").toUpperCase()}
        </span>
      </div>
      <div className="risk-score">
        <strong>{risk?.score ?? "--"}</strong><span>/ 100 risk score</span>
      </div>
      <div className="muted-copy risk-scale-note" style={{ display: "block", marginBottom: "4px" }}>
        Badge = worst factor · score = weighted composite
      </div>
      <div className="data-origin">{risk?.source || "Awaiting risk service"}</div>
      <h3>Contributing factors</h3>
      {factors.length ? (
        <ul className="factor-list">{factors.map((factor, index) => <li key={`${factorLabel(factor)}-${index}`}>{factorLabel(factor)}</li>)}</ul>
      ) : <p className="muted-copy">No risk factors reported.</p>}
      <h3>Recommended action</h3>
      {recommendations.length ? (
        <ul className="recommendation-list">
          {recommendations.map((item, index) => (
            <li key={`${recommendationLabel(item)}-${index}`}>
              <strong>{recommendationLabel(item)}</strong>
              {item?.rationale && <span>{item.rationale}</span>}
              {item?.source && <span>Source · {item.source}</span>}
            </li>
          ))}
        </ul>
      ) : <p className="muted-copy">Recommendations unavailable — showing -- until the service responds.</p>}
    </article>
  );
}
