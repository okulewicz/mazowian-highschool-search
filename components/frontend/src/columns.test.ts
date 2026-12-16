import assert from "node:assert/strict";
import test from "node:test";
import { parseColumnState } from "./columns.ts";

test("columns are expanded unless a valid saved state collapses them", () => {
  assert.deepEqual(parseColumnState(null), { filters: false, side: false });
  assert.deepEqual(parseColumnState("not json"), { filters: false, side: false });
  assert.deepEqual(parseColumnState('{"filters":true}'), { filters: true, side: false });
  assert.deepEqual(parseColumnState('{"filters":"yes","side":true}'), { filters: false, side: true });
});
