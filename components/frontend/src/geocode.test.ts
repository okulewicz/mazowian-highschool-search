import assert from "node:assert/strict";
import test from "node:test";
import { normalizeQuery, parseFeatures, searchAddress, searchUrl } from "./geocode.ts";

const feature = (coordinates: unknown, properties: unknown = {}) => ({ type: "Feature", geometry: { type: "Point", coordinates }, properties });

test("normalizes and bounds the query and builds a same-origin URL", () => {
  assert.equal(normalizeQuery("  ul.   Marszałkowska \n 1 "), "ul. Marszałkowska 1");
  assert.equal(normalizeQuery("a".repeat(500)).length, 200);
  const url = new URL(searchUrl("Żoliborz & co"), "http://x");
  assert.equal(url.pathname, "/geocode/");
  assert.equal(url.searchParams.get("q"), "Żoliborz & co");
  assert.equal(url.searchParams.get("limit"), "5");
});

test("parses GeoJSON as [lon, lat] and drops invalid features", () => {
  const items = parseFeatures({ features: [
    feature([21.0, 52.2], { name: "Dom", street: "Prosta", housenumber: "1", postcode: "00-001", city: "Warszawa" }),
    feature([21.0, 152.2], { name: "bad latitude" }),
    feature(["21", "52"]),
    { type: "Feature", geometry: { type: "LineString", coordinates: [[1, 2], [3, 4]] } },
    null,
    feature([20.5, 52.1]),
  ] });
  assert.deepEqual(items, [
    { label: "Dom, Prosta 1, 00-001 Warszawa", latitude: 52.2, longitude: 21.0 },
    { label: "52.10000, 20.50000", latitude: 52.1, longitude: 20.5 },
  ]);
  assert.deepEqual(parseFeatures({ features: [] }), []);
  assert.throws(() => parseFeatures({ nope: 1 }));
});

test("maps failures to unavailable or error and rethrows aborts", async () => {
  const controller = new AbortController();
  const reply = (status: number, body: unknown = {}) => (async () => new Response(JSON.stringify(body), { status })) as typeof fetch;
  assert.deepEqual(await searchAddress("x", controller.signal, reply(200, { features: [] })), { kind: "ok", items: [] });
  assert.deepEqual(await searchAddress("x", controller.signal, reply(502)), { kind: "unavailable" });
  assert.deepEqual(await searchAddress("x", controller.signal, reply(400)), { kind: "error" });
  assert.deepEqual(await searchAddress("x", controller.signal, reply(200, { bad: true })), { kind: "error" });
  assert.deepEqual(await searchAddress("x", controller.signal, (async () => { throw new TypeError("net"); }) as typeof fetch), { kind: "unavailable" });
  controller.abort();
  await assert.rejects(searchAddress("x", controller.signal, (async () => { throw new TypeError("net"); }) as typeof fetch));
});
