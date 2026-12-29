import React from "react";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { AuditCard } from "./AuditCard";

// Audit #13: a verification that could not be fetched is not a broken
// chain — the heading must stay neutral instead of flashing red BROKEN.
describe("AuditCard state heading", () => {
  it("shows a neutral UNAVAILABLE when verification fails to fetch", () => {
    render(
      <AuditCard
        status={{
          valid: false,
          entries_checked: 0,
          reason: "Network error",
          unavailable: true,
        }}
        busy={false}
        onVerify={() => {}}
      />,
    );

    expect(screen.getByText("UNAVAILABLE")).toBeInTheDocument();
    expect(screen.queryByText("BROKEN")).not.toBeInTheDocument();
    // Neutral styling, not the red broken-chain treatment.
    expect(screen.getByText("UNAVAILABLE").closest("article"))
      .toHaveClass("audit-unknown");
    // The detail line explains the failure without alarm.
    expect(screen.getByText("Network error")).toBeInTheDocument();
  });

  it("still reports BROKEN for a genuinely failed integrity check", () => {
    render(
      <AuditCard
        status={{
          valid: false,
          entries_checked: 12,
          reason: "Hash mismatch at entry 7",
          broken_at: "entry-7",
        }}
        busy={false}
        onVerify={() => {}}
      />,
    );

    expect(screen.getByText("BROKEN")).toBeInTheDocument();
    expect(screen.getByText("BROKEN").closest("article"))
      .toHaveClass("audit-broken");
  });

  it("reports VALID for an intact chain and UNVERIFIED before the first run", () => {
    const { unmount } = render(
      <AuditCard
        status={{ valid: true, entries_checked: 12, reason: null, broken_at: null }}
        busy={false}
        onVerify={() => {}}
      />,
    );
    expect(screen.getByText("VALID")).toBeInTheDocument();
    unmount();

    render(<AuditCard status={null} busy={false} onVerify={() => {}} />);
    expect(screen.getByText("UNVERIFIED")).toBeInTheDocument();
  });
});

// QA #10: the checked count must agree with the noun — "1 entry checked",
// never "1 entries checked".
describe("AuditCard entries pluralization", () => {
  it("uses the singular form for exactly one checked entry", async () => {
    const user = userEvent.setup();
    render(
      <AuditCard
        status={{ valid: true, entries_checked: 1, reason: null, broken_at: null }}
        busy={false}
        onVerify={() => {}}
      />,
    );

    expect(screen.getByText("1 entry checked")).toBeInTheDocument();
    expect(screen.queryByText(/entries checked/)).not.toBeInTheDocument();

    // The verification dialog words it the same way.
    await user.click(screen.getByRole("button", { name: "Verify audit chain" }));
    expect(
      screen.getByText(/1 entry checked\. The audit chain is intact\./),
    ).toBeInTheDocument();
  });

  it("uses the plural form for every other count", () => {
    const { unmount } = render(
      <AuditCard
        status={{ valid: true, entries_checked: 2, reason: null, broken_at: null }}
        busy={false}
        onVerify={() => {}}
      />,
    );
    expect(screen.getByText("2 entries checked")).toBeInTheDocument();
    unmount();

    render(
      <AuditCard
        status={{ valid: true, entries_checked: 0, reason: null, broken_at: null }}
        busy={false}
        onVerify={() => {}}
      />,
    );
    expect(screen.getByText("0 entries checked")).toBeInTheDocument();
  });
});
