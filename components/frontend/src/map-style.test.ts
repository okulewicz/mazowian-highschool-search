import assert from "node:assert/strict";
import test from "node:test";
import { mapStyle } from "./map-style.ts";

test("road style uses transportation bridge, tunnel and one-way attributes", () => {
  const layers = mapStyle("/tiles/versions/example/map.pmtiles").layers;
  const bridge = layers.find((layer) => layer.id === "road-minor-bridge-casing");
  const tunnel = layers.find((layer) => layer.id === "road-minor-tunnel-casing");
  const oneway = layers.find((layer) => layer.id === "road-oneway-arrows");

  assert.ok(bridge && bridge.type === "line");
  assert.ok(tunnel && tunnel.type === "line");
  assert.ok(oneway && oneway.type === "symbol");
  assert.ok(JSON.stringify(bridge.filter).includes('"bridge"'));
  assert.ok(JSON.stringify(bridge.paint).includes('"line-gap-width"'));
  assert.ok(JSON.stringify(tunnel.filter).includes('"tunnel"'));
  assert.ok(JSON.stringify(tunnel.paint).includes('"line-dasharray"'));
  assert.ok(JSON.stringify(oneway.filter).includes('"oneway"'));
  assert.ok(JSON.stringify(oneway.layout).includes("←"));
  assert.ok(JSON.stringify(oneway.layout).includes("→"));
});
