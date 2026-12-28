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

test.beforeEach(async ({ page }) => {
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
  await page.route("**/api/shipments/*/risk", (route) =>
    route.fulfill({ status: 404, json: { detail: "Not available yet" } }),
  );
  await page.route("**/api/shipments/*/recommendations", (route) =>
    route.fulfill({ status: 404, json: { detail: "Not available yet" } }),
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
  // Intelligence endpoints are deliberately left unfulfilled to prove the
  // dashboard degrades gracefully; abort them deterministically so the
  // fallback assertions hold whether or not a backend happens to be running.
  await page.route("**/api/shipments/*/risk", (route) => route.abort());
  await page.route("**/api/shipments/*/recommendations", (route) => route.abort());
  await page.route("**/api/environmental/**", (route) => route.abort());
  await page.routeWebSocket("**/ws/shipments/**", (socket) => {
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
  await expect(page.getByRole("button", { name: "Verify audit chain" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Cooler failure" })).toBeVisible();
  await expect(page.getByText(/Queue SYNCED/)).toBeVisible();
  await expect(page.getByText("No alternative routes returned")).toBeVisible();
  await expect(page.locator(".reroute-summary .freshness-live")).toBeVisible();
  await expect(page.getByText("4.4°C")).toBeVisible();
  await expect(page.getByText("FALLBACK", { exact: true })).toBeVisible();
  await expect(page.getByText("local estimate", { exact: true })).toBeVisible();
  await expect(page.getByText("Continue monitoring; cargo is currently within its safe range.")).toBeVisible();

  await page.getByRole("button", { name: "Start simulation" }).click();
  await expect(page.getByText("Simulation started")).toBeVisible();
  await page.getByRole("button", { name: "Cooler failure" }).click();
  await expect(page.getByText("compressor failure triggered")).toBeVisible();
  await page.getByRole("button", { name: "Stop simulation" }).click();
  await expect(page.getByText("Simulation stopped")).toBeVisible();

  await page.getByRole("button", { name: "Verify audit chain" }).click();
  await expect(page.getByText("VALID")).toBeVisible();
  await expect(page.getByText("12 entries checked")).toBeVisible();
});
