import React, { useState } from "react";

const CRACKER_COLORS = [
  "#ff5f6d",
  "#ffc371",
  "#38ef7d",
  "#4facfe",
  "#f093fb",
  "#ffe66d",
  "#ff8c42",
  "#00f5d4",
];

const CRACKER_BURSTS = [
  { id: "left", className: "cracker-burst cracker-burst-left" },
  { id: "center", className: "cracker-burst cracker-burst-center" },
  { id: "right", className: "cracker-burst cracker-burst-right" },
];

const PARTICLE_COUNT = 16;

// The checked-count drives the noun: "1 entry checked" vs "2 entries
// checked".
function entriesCheckedLabel(count) {
  const total = count ?? 0;
  return `${total} ${total === 1 ? "entry" : "entries"} checked`;
}

function CrackerCelebration({ burstKey }) {
  return (
    <div key={burstKey} className="audit-cracker-stage" aria-hidden="true">
      {CRACKER_BURSTS.map((burst) => (
        <div key={burst.id} className={burst.className}>
          {Array.from({ length: PARTICLE_COUNT }, (_, index) => {
            const angle = (360 / PARTICLE_COUNT) * index;
            const distance = index % 2 === 0 ? 115 : 82;
            const color = CRACKER_COLORS[(index + burst.id.length) % CRACKER_COLORS.length];
            const delay = `${(index % 4) * 0.04}s`;
            return (
              <span
                key={index}
                className="cracker-particle"
                style={{
                  "--cracker-angle": `${angle}deg`,
                  "--cracker-distance": `${distance}px`,
                  "--cracker-color": color,
                  "--cracker-delay": delay,
                }}
              />
            );
          })}
        </div>
      ))}
    </div>
  );
}

export function AuditCard({ status, busy, onVerify }) {
  const [dialogOpen, setDialogOpen] = useState(false);
  const [burstKey, setBurstKey] = useState(0);
  // Audit #13: a verification that could not be FETCHED is not a broken
  // chain. Render a neutral UNAVAILABLE (unknown styling) instead of red
  // BROKEN optics on a network blip; the dialog body already words it as
  // "Verification unavailable".
  const state = !status
    ? "UNVERIFIED"
    : status.unavailable
      ? "UNAVAILABLE"
      : status.valid ? "VALID" : "BROKEN";
  const stateClass = !status || status.unavailable
    ? "audit-unknown"
    : status.valid ? "audit-valid" : "audit-broken";
  const isVerified = !busy && status?.valid && !status.unavailable;

  const verify = () => {
    setDialogOpen(true);
    setBurstKey((prev) => prev + 1);
    onVerify();
  };

  return (
    <>
      <article className={`panel audit-card ${stateClass}`}>
        <div className="panel-heading">
          <div><p className="eyebrow">CHAIN OF CUSTODY</p><h2>Audit integrity</h2></div>
          <strong className="audit-state" aria-live="polite">{state}</strong>
        </div>
        <p className="audit-detail">
          {!status
            ? "Verification has not been run."
            : status.unavailable
              ? status.reason
              : `${entriesCheckedLabel(status.entries_checked)}${status.reason ? ` · ${status.reason}` : ""}`}
        </p>
        <button className="button button-subtle" onClick={verify} disabled={busy}>
          {busy ? "Verifying…" : "Verify audit chain"}
        </button>
      </article>
      {dialogOpen && (
        <div className="status-overlay">
          {isVerified && <CrackerCelebration burstKey={burstKey} />}
          <section
            className={`status-modal ${stateClass}${isVerified ? " audit-modal-verified" : ""}`}
            role="dialog"
            aria-modal="true"
            aria-labelledby="audit-dialog-title"
          >
            <p className="eyebrow">CHAIN OF CUSTODY</p>
            <div className="status-modal-heading">
              <h2 id="audit-dialog-title">Audit integrity</h2>
              <strong className="audit-state">{busy ? "CHECKING" : state}</strong>
            </div>
            <p className="status-modal-copy">
              POLARIS links each audit record to the previous record with a
              cryptographic hash. Verification checks the links and record
              contents for changes.
            </p>
            <div className="audit-result" aria-live="polite">
              {busy
                ? "Verifying the audit chain…"
                : !status
                  ? "Verification has not been run."
                  : status.unavailable
                    ? `Verification unavailable: ${status.reason}`
                    : `${entriesCheckedLabel(status.entries_checked)}. ${
                        status.valid
                          ? "The audit chain is intact."
                          : `Integrity check failed${status.reason ? `: ${status.reason}` : "."}`
                      }`}
            </div>
            {isVerified && (
              <div className="audit-celebration" role="status">
                <p className="audit-verified-banner">The audit has been verified</p>
                <p className="audit-verified-sub">
                  After checking, it is valid! The audit chain is intact.
                </p>
              </div>
            )}
            <div className="status-modal-actions">
              <button
                className="button button-subtle"
                onClick={() => setDialogOpen(false)}
              >
                Close
              </button>
              <button className="button button-primary" onClick={verify} disabled={busy}>
                {busy ? "Verifying…" : "Verify again"}
              </button>
            </div>
          </section>
        </div>
      )}
    </>
  );
}
