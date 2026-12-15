import assert from "node:assert/strict";
import test from "node:test";
import { mapStyle } from "./map-style.ts";

test("bridges and tunnels use ordinary road styling while one-way tags keep arrows", () => {
  const layers = mapStyle("/tiles/versions/example/map.pmtiles").layers;
  const layerIds = layers.map((layer) => layer.id);
  const oneway = layers.find((layer) => layer.id === "road-oneway-arrows");

  assert.ok(layerIds.includes("road-minor-casing"));
  assert.ok(layerIds.includes("road-minor-fill"));
  assert.equal(layerIds.some((id) => id.includes("bridge") || id.includes("tunnel")), false);
  assert.equal(layerIds.includes("poi-schools"), false);
  assert.equal(layerIds.includes("poi-school-labels"), false);
  assert.ok(layerIds.includes("poi-stops"));
  assert.ok(oneway && oneway.type === "symbol");
  assert.ok(JSON.stringify(oneway.filter).includes('"oneway"'));
  assert.ok(JSON.stringify(oneway.layout).includes("←"));
  assert.ok(JSON.stringify(oneway.layout).includes("→"));
});
