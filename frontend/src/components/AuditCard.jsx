import React from "react";

export function AuditCard({ status, busy, onVerify }) {
  const state = !status ? "UNVERIFIED" : status.valid ? "VALID" : "BROKEN";
  const stateClass = !status ? "audit-unknown" : status.valid ? "audit-valid" : "audit-broken";

  return (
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
            : `${status.entries_checked ?? 0} entries checked${status.reason ? ` · ${status.reason}` : ""}`}
      </p>
      <button className="button button-subtle" onClick={onVerify} disabled={busy}>
        {busy ? "Verifying…" : "Verify audit chain"}
      </button>
    </article>
  );
}
