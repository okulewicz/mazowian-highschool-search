import assert from "node:assert/strict";
import { test } from "node:test";
import { decodePolyline, parseResponse, routeQuery, validPoint } from "./route.ts";

test("validates coordinates and rejects invalid departure", () => {
  assert.equal(validPoint({ latitude: 52.2, longitude: 21 }), true);
  assert.equal(validPoint({ latitude: NaN, longitude: 21 }), false);
  assert.throws(() => routeQuery({ latitude: 100, longitude: 21 }, { latitude: 52, longitude: 21 }, "bad", "walk"));
});

test("direct walking excludes transit and transit uses OTP defaults", () => {
  const a = { latitude: 52, longitude: 21 }, b = { latitude: 52.1, longitude: 21.1 };
  assert.match(routeQuery(a, b, "2026-12-12T10:00:00Z", "walk"), /directOnly: true/);
  assert.doesNotMatch(routeQuery(a, b, "2026-12-12T10:00:00Z", "transit"), /directOnly/);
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
  const itinerary = (mode: string, route: string | null) => ({ node: {
    start: "2026-12-12T10:00:00Z", end: "2026-12-12T10:30:00Z",
    legs: [{ mode, from: { name: "A" }, to: { name: "B" }, route: route && { shortName: route } }],
  } });
  const response = { data: { planConnection: { edges: [itinerary("WALK", null), itinerary("BUS", "42")] } } };
  assert.equal(parseResponse(response, "transit")?.legs[0].route, "42");
  assert.equal(parseResponse(response, "walk")?.legs[0].mode, "WALK");
  assert.equal(parseResponse({ data: { planConnection: { edges: [itinerary("WALK", null)] } } }, "transit")?.legs[0].mode, "WALK");
});
