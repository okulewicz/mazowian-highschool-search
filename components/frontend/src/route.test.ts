import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import { decodePolyline, itineraryStats, parseResponse, routeQuery, TRANSFER_COST, validPoint } from "./route.ts";

test("validates coordinates and rejects invalid departure", () => {
  assert.equal(validPoint({ latitude: 52.2, longitude: 21 }), true);
  assert.equal(validPoint({ latitude: NaN, longitude: 21 }), false);
  assert.throws(() => routeQuery({ latitude: 100, longitude: 21 }, { latitude: 52, longitude: 21 }, "bad", "walk"));
});

test("direct walking excludes transit and transit applies transfer preferences", () => {
  const a = { latitude: 52, longitude: 21 }, b = { latitude: 52.1, longitude: 21.1 };
  assert.match(routeQuery(a, b, "2026-12-12T10:00:00Z", "walk"), /directOnly: true/);
  assert.doesNotMatch(routeQuery(a, b, "2026-12-12T10:00:00Z", "transit"), /directOnly/);
  assert.match(routeQuery(a, b, "2026-12-12T10:00:00Z", "transit"), /cost: 120, slack: "PT5M"/);
  assert.doesNotMatch(routeQuery(a, b, "2026-12-12T10:00:00Z", "walk"), /preferences:/);
});

test("decodes route geometry and handles empty or invalid responses", () => {
  assert.deepEqual(decodePolyline("_p~iF~ps|U_ulLnnqC_mqNvxq`@"), [
    [-120.2, 38.5], [-120.95, 40.7], [-126.453, 43.252],
  ]);
  assert.throws(() => decodePolyline("_"));
  assert.equal(parseResponse({ data: { planConnection: { edges: [] } } }), null);
  assert.throws(() => parseResponse({ errors: [{ message: "failed" }] }));
  const response = { data: { planConnection: { edges: [{ node: {
    start: "2026-12-12T10:00:00Z", end: "2026-12-12T10:30:00Z",
    legs: [{ mode: "WALK", from: { name: "A" }, to: { name: "B" }, route: null,
      legGeometry: { points: "_p~iF~ps|U_ulLnnqC_mqNvxq`@" } }],
  } }] } } };
  assert.equal(parseResponse(response)?.legs[0].geometry.length, 3);
});

test("prefers a transit itinerary over a direct walk when transit is requested", () => {
  const itinerary = (mode: string, route: string | null, start = "2026-12-12T10:00:00Z", generalizedCost = 1800) => ({ node: {
    start, end: "2026-12-12T11:00:00Z", generalizedCost,
    legs: [{ mode, from: { name: "A" }, to: { name: "B" }, route: route && { shortName: route } }],
  } });
  const response = { data: { planConnection: { edges: [itinerary("WALK", null), itinerary("BUS", "42")] } } };
  assert.equal(parseResponse(response, "transit", "2026-12-12T10:00:00Z")?.legs[0].route, "42");
  assert.equal(parseResponse(response, "walk")?.legs[0].mode, "WALK");
  assert.equal(parseResponse({ data: { planConnection: { edges: [itinerary("WALK", null)] } } }, "transit", "2026-12-12T10:00:00Z")?.legs[0].mode, "WALK");
  const alternatives = { data: { planConnection: { edges: [
    itinerary("BUS", "early", "2026-12-12T10:00:00Z", 1500),
    itinerary("BUS", "late", "2026-12-12T10:30:00Z", 1000),
    itinerary("BUS", "better", "2026-12-12T10:01:00Z", 1200),
  ] } } };
  assert.equal(parseResponse(alternatives, "transit", "2026-12-12T10:00:00Z")?.legs[0].route, "better");
});

test("compares transfer penalties on synthetic, feasible alternatives", (context) => {
  type Alternative = { id: string; ride: number; walk: number; transferWait: number; transfers: number; initialWait: number };
  type Scenario = { name: string; expected: string; alternatives: Alternative[] };
  const scenarios: Scenario[] = JSON.parse(readFileSync(new URL("../tests/routing-cases.json", import.meta.url), "utf8"));
  const departure = "2030-01-01T08:00:00Z";
  const penalties = [0, 60, 120, 180, 300, 600, 900];
  const results = penalties.map((penalty) => {
    const failures = scenarios.filter((scenario) => {
      const edges = scenario.alternatives.map((alternative) => ({ node: {
        start: new Date(Date.parse(departure) + alternative.initialWait * 1000).toISOString(),
        end: "2030-01-01T10:00:00Z",
        generalizedCost: alternative.ride + 2 * alternative.walk + alternative.transferWait +
          600 * (alternative.transfers + 1) + penalty * alternative.transfers,
        legs: Array.from({ length: alternative.transfers + 1 }, () => ({
          mode: "BUS", from: { name: "A" }, to: { name: "B" }, route: { shortName: alternative.id },
        })),
      } }));
      assert.ok(scenario.alternatives.every((alternative) => alternative.transferWait >= 300 * alternative.transfers));
      return parseResponse({ data: { planConnection: { edges } } }, "transit", departure)?.legs[0].route !== scenario.expected;
    }).map((scenario) => scenario.name);
    context.diagnostic(`${penalty}: ${failures.length} disagreements${failures.length ? ` (${failures.join("; ")})` : ""}`);
    return { penalty, failures };
  });
  assert.deepEqual(results.map(({ failures }) => failures.length), [1, 1, 0, 0, 0, 1, 2]);
  const minFailures = Math.min(...results.map(({ failures }) => failures.length));
  assert.equal(TRANSFER_COST, results.find(({ failures }) => failures.length === minFailures)?.penalty);
});

test("rejects invalid transit costs and keeps the first result on a score tie", () => {
  const itinerary = (route: string, cost: unknown) => ({ node: {
    start: "2030-01-01T08:00:00Z", end: "2030-01-01T09:00:00Z", generalizedCost: cost,
    legs: [{ mode: "BUS", from: { name: "A" }, to: { name: "B" }, route: { shortName: route } }],
  } });
  const response = (edges: unknown[]) => ({ data: { planConnection: { edges } } });
  for (const cost of [undefined, null, -1, 0, NaN, Infinity, "123"]) {
    assert.throws(() => parseResponse(response([itinerary("bad", cost)]), "transit", "2030-01-01T08:00:00Z"),
      /nieprawidłowy koszt trasy/);
  }
  assert.throws(() => parseResponse(response([itinerary("valid", 600), itinerary("uncomputed", 0)]),
    "transit", "2030-01-01T08:00:00Z"), /nieprawidłowy koszt trasy/);
  assert.equal(parseResponse(response([itinerary("first", 600), itinerary("second", 600)]),
    "transit", "2030-01-01T08:00:00Z")?.legs[0].route, "first");
});

test("itinerary stats count transfers, walking and waiting", () => {
  const leg = (transit: boolean, duration: number | null) => ({ mode: transit ? "BUS" : "WALK", from: "a", to: "b", route: null, transit, duration, geometry: [] });
  const itinerary = { start: "2026-12-14T07:30:00+01:00", end: "2026-12-14T08:10:00+01:00", legs: [leg(false, 300), leg(true, 900), leg(true, 600), leg(false, 240)] };
  assert.deepEqual(itineraryStats(itinerary), { transfers: 1, walkMinutes: 9, waitMinutes: 6 });
  assert.deepEqual(itineraryStats({ ...itinerary, legs: [leg(false, null)] }), { transfers: 0, walkMinutes: null, waitMinutes: null });
  const bike = { ...leg(false, 1800), mode: "BICYCLE" };
  assert.deepEqual(itineraryStats({ ...itinerary, legs: [bike] }), { transfers: 0, walkMinutes: null, waitMinutes: 10 });
});