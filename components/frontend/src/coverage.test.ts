import assert from "node:assert/strict";
import test from "node:test";
import { schoolCoverageLines, schoolCoverageSource, wtpCoverageRing } from "./coverage.ts";

const ring = [[20, 52], [21, 52], [21, 53], [20, 52]];

test("WTP coverage comes only from a closed hull of the warsaw source", () => {
  assert.deepEqual(wtpCoverageRing([{ id: "wkd" }, { id: "warsaw", coverage_hull: ring }]), ring);
  assert.equal(wtpCoverageRing([{ id: "wkd", coverage_hull: ring }]), null);
  assert.equal(wtpCoverageRing([{ id: "warsaw", coverage_hull: null }]), null);
  assert.equal(wtpCoverageRing([{ id: "warsaw", coverage_hull: [[20, 52], [21, 52], [21, 53], [9, 9]] }]), null);
  assert.equal(wtpCoverageRing([{ id: "warsaw", coverage_hull: [[20, "x"], [1, 1], [2, 2], [20, "x"]] }]), null);
  assert.equal(wtpCoverageRing("nope"), null);
});

test("school coverage accepts only a non-empty MultiLineString outline", () => {
  const good = { features: [{ geometry: { type: "MultiLineString", coordinates: [ring] } }],
    source: { attribution: "GUGiK", retrieved_at: "2026-12-17T00:00:00+00:00" } };
  assert.deepEqual(schoolCoverageLines(good), [ring]);
  assert.deepEqual(schoolCoverageSource(good), { attribution: "GUGiK", retrievedAt: "2026-12-17T00:00:00+00:00" });
  assert.equal(schoolCoverageLines({ features: [{ geometry: { type: "MultiLineString", coordinates: [] } }] }), null);
  assert.equal(schoolCoverageLines({ features: [{ geometry: { type: "Polygon", coordinates: [ring] } }] }), null);
  assert.equal(schoolCoverageLines(null), null);
  assert.equal(schoolCoverageSource({}), null);
});
