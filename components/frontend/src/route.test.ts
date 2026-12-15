import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import { arrivalTimestamp, cacheRouteGeometry, decodePolyline, itineraryStats, parseResponse, routeGeometryKey, routeQuery, TRANSFER_COST, validPoint } from "./route.ts";

test("validates coordinates, arrival times, and Warsaw timezone conversion", () => {
  assert.equal(validPoint({ latitude: 52.2, longitude: 21 }), true);
  assert.equal(validPoint({ latitude: NaN, longitude: 21 }), false);
  assert.throws(() => routeQuery({ latitude: 100, longitude: 21 }, { latitude: 52, longitude: 21 }, "bad", "walk"));
  assert.equal(arrivalTimestamp("2026-12-15", "07:50"), "2026-12-15T06:50:00.000Z");
  assert.equal(arrivalTimestamp("2026-06-16", "07:50"), "2026-06-16T05:50:00.000Z");
  assert.throws(() => arrivalTimestamp("2026-02-31", "07:50"));
  assert.throws(() => arrivalTimestamp("2026-12-15", "25:00"));
});

test("queries use a latest arrival, direct walking excludes transit, and transit applies transfer preferences", () => {
  const a = { latitude: 52, longitude: 21 }, b = { latitude: 52.1, longitude: 21.1 };
  const walking = routeQuery(a, b, "2026-12-15T06:50:00Z", "walk");
  const transit = routeQuery(a, b, "2026-12-15T06:50:00Z", "transit");
  assert.match(walking, /directOnly: true/);
  assert.match(walking, /latestArrival: "2026-12-15T06:50:00Z"/);
  assert.doesNotMatch(walking, /earliestDeparture/);
  assert.doesNotMatch(transit, /directOnly/);
  assert.match(transit, /cost: 120, slack: "PT5M"/);
  assert.doesNotMatch(walking, /preferences:/);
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

test("caches comparison route geometry separately for each mode", () => {
  const routes = new Map<string, [number, number][]>();
  const transit: [number, number][] = [[21, 52.23], [20.98, 52.24]];
  const bike: [number, number][] = [[21, 52.23], [21.02, 52.22], [20.98, 52.24]];
  cacheRouteGeometry(routes, "school", "transit", [{ geometry: transit }]);
  cacheRouteGeometry(routes, "school", "bike", [{ geometry: bike }]);
  assert.deepEqual(routes.get(routeGeometryKey("school", "transit")), transit);
  assert.deepEqual(routes.get(routeGeometryKey("school", "bike")), bike);
});

test("prefers a transit itinerary over a direct walk when transit is requested", () => {
  const itinerary = (mode: string, route: string | null, end = "2026-12-12T11:00:00Z", generalizedCost = 1800) => ({ node: {
    start: "2026-12-12T10:00:00Z", end, generalizedCost,
    legs: [{ mode, from: { name: "A" }, to: { name: "B" }, route: route && { shortName: route } }],
  } });
  const response = { data: { planConnection: { edges: [itinerary("WALK", null), itinerary("BUS", "42")] } } };
  assert.equal(parseResponse(response, "transit", "2026-12-12T11:00:00Z")?.legs[0].route, "42");
  assert.equal(parseResponse(response, "walk")?.legs[0].mode, "WALK");
  assert.equal(parseResponse({ data: { planConnection: { edges: [itinerary("WALK", null)] } } }, "transit", "2026-12-12T11:00:00Z")?.legs[0].mode, "WALK");
  const alternatives = { data: { planConnection: { edges: [
    itinerary("BUS", "early", "2026-12-12T10:00:00Z", 1500),
    itinerary("BUS", "late", "2026-12-12T10:30:00Z", 1000),
    itinerary("BUS", "better", "2026-12-12T10:59:00Z", 1200),
  ] } } };
  assert.equal(parseResponse(alternatives, "transit", "2026-12-12T11:00:00Z")?.legs[0].route, "better");
});

test("compares transfer penalties on synthetic, feasible alternatives", (context) => {
  type Alternative = { id: string; ride: number; walk: number; transferWait: number; transfers: number; earlyArrival: number };
  type Scenario = { name: string; expected: string; alternatives: Alternative[] };
  const scenarios: Scenario[] = JSON.parse(readFileSync(new URL("../tests/routing-cases.json", import.meta.url), "utf8"));
  const latestArrival = "2030-01-01T10:00:00Z";
  const penalties = [0, 60, 120, 180, 300, 600, 900];
  const results = penalties.map((penalty) => {
    const failures = scenarios.filter((scenario) => {
      const edges = scenario.alternatives.map((alternative) => ({ node: {
        start: new Date(Date.parse(latestArrival) - 2 * 60 * 60 * 1000).toISOString(),
        end: new Date(Date.parse(latestArrival) - alternative.earlyArrival * 1000).toISOString(),
        generalizedCost: alternative.ride + 2 * alternative.walk + alternative.transferWait +
          600 * (alternative.transfers + 1) + penalty * alternative.transfers,
        legs: Array.from({ length: alternative.transfers + 1 }, () => ({
          mode: "BUS", from: { name: "A" }, to: { name: "B" }, route: { shortName: alternative.id },
        })),
      } }));
      assert.ok(scenario.alternatives.every((alternative) => alternative.transferWait >= 300 * alternative.transfers));
      return parseResponse({ data: { planConnection: { edges } } }, "transit", latestArrival)?.legs[0].route !== scenario.expected;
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