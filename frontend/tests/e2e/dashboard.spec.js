import { expect, test } from "@playwright/test";

const shipment = {
  shipment_id: "VAC-CHN-BLR-001",
  origin: { lat: 13.0827, lon: 80.2707, name: "Chennai" },
  destination: { lat: 12.9716, lon: 77.5946, name: "Bengaluru" },
  route: [
    { lat: 13.0827, lon: 80.2707, name: "Chennai" },
    { lat: 12.9716, lon: 77.5946, name: "Bengaluru" },
  ],
  holdover_spec: { min_temp: 2, max_temp: 8, max_excursion_time: 3600 },
};

let sendShipmentReading;

test.beforeEach(async ({ page }) => {
  sendShipmentReading = undefined;
  await page.route("**/api/shipments", (route) =>
    route.fulfill({ json: [shipment] }),
  );
  await page.route("**/api/shipments/*/history**", (route) =>
    route.fulfill({
      json: {
        shipment_id: shipment.shipment_id,
        readings: [{
          reading_id: "e2e-reading-1",
          shipment_id: shipment.shipment_id,
          timestamp: new Date().toISOString(),
          temperature: 4.2,
          humidity: 65,
          compressor_status: "working",
          door_state: "closed",
          trust_score: 96,
          sequence_number: 1,
          location: { lat: 13.0827, lon: 80.2707 },
        }],
      },
    }),
  );
  // Idle intelligence state: 200 + status "idle" until the first tick.
  await page.route("**/api/shipments/*/risk", (route) =>
    route.fulfill({
      json: {
        status: "idle",
        shipment_id: shipment.shipment_id,
        detail: "No telemetry processed yet.",
      },
    }),
  );
  await page.route("**/api/shipments/*/recommendations", (route) =>
    route.fulfill({
      json: {
        status: "idle",
        shipment_id: shipment.shipment_id,
        detail: "No telemetry processed yet.",
      },
    }),
  );
  await page.route("**/api/environmental/route/*", (route) =>
    route.fulfill({ status: 404, json: { detail: "Not available yet" } }),
  );
  await page.route("**/api/alerts**", (route) =>
    route.fulfill({ json: [] }),
  );
  await page.route("**/api/simulation/start**", (route) =>
    route.fulfill({ json: { status: "started" } }),
  );
  await page.route("**/api/simulation/fast-forward**", (route) =>
    route.fulfill({
      json: {
        status: "arriving",
        shipment_id: shipment.shipment_id,
        route_progress: 1,
        message: "Demo journey fast-forwarded to the destination",
      },
    }),
  );
  await page.route("**/api/simulation/stop**", (route) =>
    route.fulfill({ json: { status: "stopped" } }),
  );
  await page.route("**/api/simulation/scenario", (route) =>
    route.fulfill({ json: { status: "triggered" } }),
  );
  await page.route("**/api/audit/verify", (route) =>
    route.fulfill({
      json: {
        valid: true,
        entries_checked: 12,
        broken_at: null,
        reason: null,
      },
    }),
  );
  await page.route("**/api/shipments/*/queue-status", (route) =>
    route.fulfill({
      json: {
        shipment_id: shipment.shipment_id,
        signal_loss_active: false,
        queued_count: 0,
        oldest_queued_at: null,
        newest_queued_at: null,
        next_sequence_number: null,
        total_queued_all_shipments: 0,
      },
    }),
  );
  await page.route("**/api/shipments/*/reroute-options**", (route) =>
    route.fulfill({
      json: {
        shipment_id: shipment.shipment_id,
        origin: shipment.origin,
        destination: shipment.destination,
        current_route: {
          distance_km: 291.4,
          duration_min: 320.5,
          coordinates: [[80.2707, 13.0827], [77.5946, 12.9716]],
        },
        alternatives: [],
        max_alternatives_requested: 2,
        provenance: { source: "live", fetched_at: new Date().toISOString(), is_stale: false },
      },
    }),
  );
  // Auth endpoints (Pass 3): the demo login always succeeds against these
  // mocks; nothing calls them unless a token is stored, so the default
  // AUTH_ENABLED=false experience stays login-wall-free.
  await page.route("**/api/auth/login", (route) =>
    route.fulfill({
      json: {
        access_token: "e2e-token",
        token_type: "bearer",
        expires_in: 3600,
        user: { username: "operator", role: "operator" },
      },
    }),
  );
  await page.route("**/api/auth/me", (route) =>
    route.fulfill({
      json: {
        username: "operator",
        role: "operator",
        issuer: "polaris-demo",
        expires_at: null,
        auth_enabled: true,
      },
    }),
  );
  await page.route("**/api/demo/reset", (route) =>
    route.fulfill({
      json: {
        status: "reset",
        shipments_seeded: 2,
        cleared: ["readings", "alerts", "audit_entries", "offline_queue", "shipments"],
        audit_entry_id: "audit-e2e-fresh",
      },
    }),
  );
  // Audit #10: the idle-200 mocks above are the shipped contract and must
  // actually serve — no abort overrides here. The network-failure fallback
  // has its own test below, which re-registers aborts at test scope (the
  // last registered route wins, so it shadows the idle mocks for that test
  // only).
  await page.routeWebSocket("**/ws/shipments/**", (socket) => {
    sendShipmentReading = (reading) => socket.send(JSON.stringify({
      type: "sensor_update",
      data: reading,
    }));
    setTimeout(() => socket.send(JSON.stringify({
      type: "sensor_update",
      data: {
        reading_id: "e2e-reading-live",
        shipment_id: shipment.shipment_id,
        timestamp: new Date().toISOString(),
        temperature: 4.4,
        humidity: 64,
        compressor_status: "working",
        door_state: "closed",
        trust_score: 95,
        sequence_number: 2,
        route_progress: 0.1,
        location: { lat: 13.0, lon: 80.0 },
      },
    })), 100);
  });
  await page.routeWebSocket("**/ws/alerts", () => {});
});

test("shows shipments and core controls", async ({ page }) => {
  await page.goto("/");

  await expect(page.getByRole("heading", { name: "Operations overview" })).toBeVisible();
  await expect(page.getByRole("combobox", { name: "Shipment" })).toHaveValue("VAC-CHN-BLR-001");
  await expect(page.getByRole("button", { name: "Start simulation" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Cooler failure" })).toBeVisible();
  const themePicker = page.getByRole("combobox", { name: "Color theme" });
  await themePicker.selectOption("christmas");
  await expect.poll(() => page.locator(".button-primary").evaluate((button) =>
    getComputedStyle(button).backgroundImage,
  )).toContain("rgb(209, 75, 88)");
  await expect.poll(() => page.locator(".speed-control input").evaluate((slider) =>
    getComputedStyle(slider).accentColor,
  )).toBe("rgb(240, 120, 130)");
  await themePicker.selectOption("autumn");
  await expect.poll(() => page.locator(".button-primary").evaluate((button) =>
    getComputedStyle(button).backgroundImage,
  )).toContain("rgb(215, 131, 67)");
  await expect.poll(() => page.locator(".speed-control input").evaluate((slider) =>
    getComputedStyle(slider).accentColor,
  )).toBe("rgb(233, 163, 91)");
  await themePicker.selectOption("light");
  // AUTH_ENABLED=false default: no login wall; account sign-in remains
  // available from Account management for the RBAC demo.
  await page.getByRole("button", { name: "Account management" }).click();
  await expect(page.getByRole("button", { name: "Sign in" })).toBeVisible();
  await page.getByRole("button", { name: "Home" }).click();
  await expect(page.getByText(/Queue SYNCED/)).toBeVisible();
  await page.getByRole("tab", { name: "Route & environment" }).click();
  await expect(page.getByRole("combobox", { name: "Map view" })).toHaveValue("street");
  await page.getByRole("combobox", { name: "Map view" }).selectOption("satellite");
  await expect(page.getByRole("combobox", { name: "Map view" })).toHaveValue("satellite");
  await page.getByRole("combobox", { name: "Map view" }).selectOption("terrain");
  await expect(page.getByRole("combobox", { name: "Map view" })).toHaveValue("terrain");
  await page.getByRole("combobox", { name: "Map view" }).selectOption("street");
  await page.locator(".map-card").scrollIntoViewIfNeeded();
  const stickyTabsBox = await page.locator(".home-tabs").boundingBox();
  expect(stickyTabsBox.y).toBeLessThanOrEqual(1);
  await expect(page.getByText("No alternative routes returned")).toBeVisible();
  await expect(page.locator(".reroute-summary .freshness-live")).toBeVisible();
  await expect(page.getByText("4.4°C")).toBeVisible();
  await expect(page.getByText("FALLBACK", { exact: true })).toBeVisible();
  await expect(page.getByText("local estimate", { exact: true })).toBeVisible();
  await expect(page.getByText("Continue monitoring; cargo is currently within its safe range.")).toBeVisible();

  // The ambient mock reading above puts the dashboard in the "engine
  // already running" state: under the unified run gating (audit #1/#7)
  // Start is disabled until the run is stopped. Clear it deterministically
  // (the 4.4°C reading proves telemetry has arrived), then run the flow.
  await page.getByRole("button", { name: "Stop simulation" }).click();
  await expect(page.getByText("Simulation stopped")).toBeVisible();
  await page.getByRole("button", { name: "Start simulation" }).click();
  await expect(page.getByText("Simulation started")).toBeVisible();
  await page.getByRole("button", { name: "Cooler failure" }).click();
  await expect(page.getByText("compressor failure triggered")).toBeVisible();
  await page.getByRole("button", { name: "Stop simulation" }).click();
  await expect(page.getByText("Simulation stopped")).toBeVisible();

  await page.getByRole("tab", { name: "Assurance" }).click();
  await expect(page.getByRole("button", { name: "Verify audit chain" })).toBeVisible();
  await page.getByRole("button", { name: "Verify audit chain" }).click();
  const auditDialog = page.getByRole("dialog", { name: "Audit integrity" });
  await expect(auditDialog).toBeVisible();
  await expect(auditDialog.getByText("VALID", { exact: true })).toBeVisible();
  await expect(auditDialog.getByText(/^12 entries checked/)).toBeVisible();
  await expect(auditDialog.getByText(/After checking, it is valid!/)).toBeVisible();
});

test("speed notifications use the Christmas and Autumn theme accents", async ({ page }) => {
  await page.route("**/api/simulation/speed**", (route) =>
    route.fulfill({ json: { status: "ok" } }),
  );
  await page.goto("/");
  const themePicker = page.getByRole("combobox", { name: "Color theme" });
  const speedSlider = page.getByRole("slider", { name: "Demo journey speed" });
  const speedNotice = page.locator(".notice:not(.notice-error)");

  await expect(speedSlider).toBeEnabled();
  await themePicker.selectOption("christmas");
  await speedSlider.focus();
  await speedSlider.press("End");
  await expect(page.getByText("Demo journey speed set to 1000×")).toBeVisible();
  await expect.poll(() => speedNotice.evaluate((notice) =>
    getComputedStyle(notice).borderLeftColor,
  )).toBe("rgb(240, 120, 130)");

  await themePicker.selectOption("autumn");
  await speedSlider.press("Home");
  await expect(page.getByText("Demo journey speed set to 1×")).toBeVisible();
  await expect.poll(() => speedNotice.evaluate((notice) =>
    getComputedStyle(notice).borderLeftColor,
  )).toBe("rgb(233, 163, 91)");
});

test("fast-forwards the journey and confirms successful delivery", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByRole("combobox", { name: "Shipment" }))
    .toHaveValue(shipment.shipment_id);
  await expect.poll(() => typeof sendShipmentReading).toBe("function");

  // Wait for the ambient mock reading (4.4°C): it marks the engine as
  // already running, so the unified gating (audit #7) holds Start off
  // until a Stop clears it. Deterministic instead of racing the 100 ms
  // mock timer.
  await expect(page.getByText("4.4°C")).toBeVisible();
  await page.getByRole("button", { name: "Stop simulation" }).click();
  await expect(page.getByText("Simulation stopped")).toBeVisible();
  await page.getByRole("button", { name: "Start simulation" }).click();
  await expect(page.getByRole("button", { name: "Fast-forward to destination" })).toBeEnabled();
  await page.getByRole("button", { name: "Fast-forward to destination" }).click();
  await expect(page.getByText("Demo journey fast-forwarded to destination")).toBeVisible();

  sendShipmentReading({
    reading_id: "e2e-arrival-reading",
    shipment_id: shipment.shipment_id,
    timestamp: new Date().toISOString(),
    temperature: 4.2,
    humidity: 65,
    compressor_status: "working",
    door_state: "closed",
    trust_score: 96,
    sequence_number: 3,
    route_progress: 1,
    location: shipment.destination,
  });

  const arrivalDialog = page.getByRole("dialog", { name: "Destination reached" });
  await expect(arrivalDialog).toBeVisible();
  await expect(arrivalDialog.getByText(/successfully reached Bengaluru/)).toBeVisible();
  await arrivalDialog.getByRole("button", { name: "Continue monitoring" }).click();
  await expect(arrivalDialog).not.toBeVisible();
});

test("signs in through the auth dialog and shows the role chip", async ({ page }) => {
  await page.goto("/");

  await page.getByRole("button", { name: "Account management" }).click();
  await page.getByRole("button", { name: "Sign in" }).click();
  const dialog = page.getByRole("dialog");
  await expect(dialog).toBeVisible();
  await dialog.getByLabel("Username").fill("operator");
  await dialog.getByLabel("Password").fill("demo-operator");
  await dialog.getByRole("button", { name: "Sign in" }).click();

  await expect(page.getByText("Signed in as operator (operator).")).toBeVisible();
  await expect(page.locator(".auth-user")).toHaveText("operator");
  await expect(page.locator(".auth-role")).toHaveText("operator");
  expect(
    await page.evaluate(() => window.localStorage.getItem("polaris_auth_token")),
  ).toBe("e2e-token");

  await page.getByRole("button", { name: "Sign out" }).click();
  await expect(page.getByText("Signed out.")).toBeVisible();
  await expect(page.getByRole("button", { name: "Sign in" })).toBeVisible();
});

test("resets the demo through the confirmation step", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByRole("combobox", { name: "Shipment" }))
    .toHaveValue("VAC-CHN-BLR-001");

  // Cancel path: no reset without confirming.
  await page.getByRole("button", { name: "Reset demo" }).click();
  await expect(page.getByText("Reset all demo data?")).toBeVisible();
  await page.getByRole("button", { name: "Cancel" }).click();
  await expect(page.getByText("Reset all demo data?")).not.toBeVisible();

  // Confirm path: reset runs and reports the seeded shipments.
  await page.getByRole("button", { name: "Reset demo" }).click();
  await page.getByRole("button", { name: "Confirm reset" }).click();
  await expect(page.getByText("Demo reset — 2 shipments seeded")).toBeVisible();
});

test("degrades to local estimates when the intelligence endpoints are unreachable", async ({ page }) => {
  // Audit #10: network-failure fallback as a dedicated test. These aborts
  // are registered after the beforeEach idle mocks, and Playwright gives
  // precedence to the last registered route — so this test exercises the
  // down-service path while the default suite keeps the idle-200 contract
  // live.
  await page.route("**/api/shipments/*/risk", (route) => route.abort());
  await page.route("**/api/shipments/*/recommendations", (route) => route.abort());
  await page.route("**/api/environmental/**", (route) => route.abort());
  await page.goto("/");

  // The dashboard stays usable and falls back to the local estimate.
  await expect(page.getByRole("heading", { name: "Operations overview" })).toBeVisible();
  await expect(page.getByText("local estimate", { exact: true })).toBeVisible();
  await expect(page.getByText("Continue monitoring; cargo is currently within its safe range.")).toBeVisible();
  await page.getByRole("tab", { name: "Route & environment" }).click();
  await expect(page.getByText("FALLBACK", { exact: true })).toBeVisible();
});
