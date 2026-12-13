import assert from "node:assert/strict";
import { test } from "node:test";
import { scheduleSummary } from "./sources.ts";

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
