import assert from "node:assert/strict";
import test from "node:test";
import { mapStyle } from "./map-style.ts";

test("roads keep casings above narrower fills without special bridge or school layers", () => {
  const layers = mapStyle("/tiles/versions/example/map.pmtiles").layers;
  const layerIds = layers.map((layer) => layer.id);
  const oneway = layers.find((layer) => layer.id === "road-oneway-arrows");
  const places = layers.find((layer) => layer.id === "places");
  const roadGroups = ["service", "minor", "tertiary", "secondary", "primary", "motorway"];

  assert.ok(layerIds.includes("road-minor-casing"));
  assert.ok(layerIds.includes("road-minor-fill"));
  assert.ok(places && places.type === "symbol");
  assert.deepEqual(places.layout["symbol-sort-key"], ["match", ["get", "class"], "city", 0, "town", 1, "village", 2, 3]);
  assert.deepEqual(places.layout["text-size"], [
    "interpolate",
    ["linear"],
    ["zoom"],
    5, ["match", ["get", "class"], "city", 13, "town", 12, "village", 10, 9],
    12, ["match", ["get", "class"], "city", 18, "town", 16, "village", 13, 11],
  ]);
  assert.equal(layerIds.some((id) => id.includes("bridge") || id.includes("tunnel")), false);
  assert.equal(layerIds.includes("poi-schools"), false);
  assert.equal(layerIds.includes("poi-school-labels"), false);
  assert.ok(layerIds.includes("poi-stops"));
  for (const [index, group] of roadGroups.entries()) {
    const casing = layerIds.indexOf(`road-${group}-casing`);
    const fill = layerIds.indexOf(`road-${group}-fill`);
    assert.ok(casing >= 0 && casing < fill);
    if (index > 0) {
      assert.ok(layerIds.indexOf(`road-${roadGroups[index - 1]}-fill`) < casing);
    }
  }
  const byId = (id: string) => layers.find((layer) => layer.id === id);
  assert.equal(byId("buildings")?.minzoom, 14);
  assert.equal(JSON.stringify(byId("buildings")).includes("outline"), false);
  assert.equal(byId("landuse")?.minzoom, 10);
  assert.equal(byId("road-minor-casing")?.minzoom, 14);
  assert.equal(byId("road-minor-fill")?.minzoom, 11);
  assert.equal(JSON.stringify(byId("road-paths")).includes("dasharray"), false);
  assert.equal(byId("road-labels-major")?.minzoom, 13);
  assert.equal(byId("road-labels")?.minzoom, 14);
  assert.equal(oneway?.minzoom, 16);
  assert.equal(oneway?.type === "symbol" && oneway.layout["symbol-spacing"], 300);
  assert.ok(oneway && oneway.type === "symbol");
  assert.ok(JSON.stringify(oneway.filter).includes('"oneway"'));
  assert.ok(JSON.stringify(oneway.layout).includes("←"));
  assert.ok(JSON.stringify(oneway.layout).includes("→"));
});
