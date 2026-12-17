import assert from "node:assert/strict";
import test from "node:test";
import { basemapSource, tileVersion } from "./basemap.ts";

const version = "a".repeat(64);

test("tile version is accepted only from a valid schema 1 manifest", () => {
  assert.equal(tileVersion({ schema_version: 1, version }), version);
  for (const manifest of [null, {}, { version }, { schema_version: 2, version }, { schema_version: 1, version: "wrong" }, { schema_version: 1, version: version.toUpperCase() }]) {
    assert.equal(tileVersion(manifest), null);
  }
});

test("basemap tiles are requested from the versioned raster path", () => {
  const source = basemapSource(version, "https://example.test");
  assert.deepEqual(source.tiles, [`https://example.test/tiles/raster/${version}/{z}/{x}/{y}.png?style=2`]);
  assert.equal(source.tileSize, 256);
});
