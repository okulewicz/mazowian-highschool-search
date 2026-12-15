import assert from "node:assert/strict";
import { test } from "node:test";
import { oldestTuesdayForWtp, scheduleSummary } from "./sources.ts";

test("reports the actual coverage and warns about dates outside its validity", () => {
  const feeds = [{ kind: "static-gtfs", id: "wkd", service_valid_from: "2026-01-01", service_valid_to: "2026-12-12" }];
  assert.match(scheduleSummary(feeds, "2026-12-13"), /wkd.*tylko te źródła.*poza zakresem/);
  assert.doesNotMatch(scheduleSummary(feeds, "2026-12-01"), /poza zakresem/);
  assert.match(scheduleSummary(feeds, "2025-12-31"), /poza zakresem/);
});

test("reports missing feeds and unknown validity", () => {
  assert.match(scheduleSummary([], "2026-12-01"), /Brak danych/);
  assert.match(scheduleSummary([{ kind: "static-gtfs", id: "bus" }], "2026-12-01"), /brak informacji o ważności/);
});

test("chooses the oldest Tuesday within the current WTP service bounds", () => {
  const wtp = { kind: "static-gtfs", id: "warsaw", service_valid_from: "2026-12-14", service_valid_to: "2027-01-11" };
  assert.equal(oldestTuesdayForWtp([wtp]), "2026-12-15");
  assert.equal(oldestTuesdayForWtp([{ ...wtp, service_valid_from: "2026-12-16", service_valid_to: "2026-12-31" }]), "2026-12-22");
  assert.equal(oldestTuesdayForWtp([{ ...wtp, service_valid_from: "2026-12-16", service_valid_to: "2026-12-21" }]), null);
  assert.equal(oldestTuesdayForWtp([{ ...wtp, service_valid_from: "2026-02-31" }]), null);
  assert.equal(oldestTuesdayForWtp([{ ...wtp, id: "wkd" }]), null);
});
