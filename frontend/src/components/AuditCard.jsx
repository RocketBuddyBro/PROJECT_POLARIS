import React, { useState } from "react";

export function AuditCard({ status, busy, onVerify }) {
  const [dialogOpen, setDialogOpen] = useState(false);
  const state = !status ? "UNVERIFIED" : status.valid ? "VALID" : "BROKEN";
  const stateClass = !status ? "audit-unknown" : status.valid ? "audit-valid" : "audit-broken";

  const verify = () => {
    setDialogOpen(true);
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
              : `${status.entries_checked ?? 0} entries checked${status.reason ? ` · ${status.reason}` : ""}`}
        </p>
        <button className="button button-subtle" onClick={verify} disabled={busy}>
          {busy ? "Verifying…" : "Verify audit chain"}
        </button>
      </article>
      {dialogOpen && (
        <div className="status-overlay">
          <section
            className={`status-modal ${stateClass}`}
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
                    : `${status.entries_checked ?? 0} entries checked. ${
                        status.valid
                          ? "The audit chain is intact."
                          : `Integrity check failed${status.reason ? `: ${status.reason}` : "."}`
                      }`}
            </div>
            {!busy && status?.valid && !status.unavailable && (
              <p className="audit-celebration" role="status">
                After checking, it is valid! The audit chain is intact.
              </p>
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
