import assert from "node:assert/strict";
import test from "node:test";
import { formatVersion } from "./version.ts";

test("release tags show only the version; commits after the tag show the count", () => {
  assert.equal(formatVersion("1.3.4-0-gabc1234"), "1.3.4");
  assert.equal(formatVersion("v1.3.4-7-gabc1234"), "1.3.4+7 (abc1234)");
  assert.equal(formatVersion("1.3.4-0-gabc1234-dirty"), "1.3.4+0 (abc1234, zmiany lokalne)");
  assert.equal(formatVersion("1.4.0-rc.1-2-gabc1234"), "1.4.0-rc.1+2 (abc1234)");
});

test("missing or unparsable describe output falls back", () => {
  assert.equal(formatVersion(undefined), "dev");
  assert.equal(formatVersion(""), "dev");
  assert.equal(formatVersion("abc1234"), "abc1234");
});
