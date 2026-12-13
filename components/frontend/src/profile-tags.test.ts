import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { EMPTY_TAG_CONFIG, classTags, matchesSubjects, matchesTags, parseTagConfig, subjectCode } from "./profile-tags.ts";

const config = parseTagConfig(JSON.parse(readFileSync(new URL("../config/profile-tags.json", import.meta.url), "utf8")));

test("the shipped mapping is valid and only refers to declared tags", () => {
  assert.ok(config.tags.includes("inne"));
  for (const [code, subject] of Object.entries(config.subjects)) {
    assert.equal(subjectCode(code), code);
    for (const tag of subject.tags) assert.ok(config.tags.includes(tag), `${code}: ${tag}`);
  }
  for (const tags of Object.values(config.classTypes)) for (const tag of tags) assert.ok(config.tags.includes(tag));
});

test("rejects a malformed mapping", () => {
  assert.throws(() => parseTagConfig(null));
  assert.throws(() => parseTagConfig({ version: 2, tags: [], subjects: {}, class_types: {} }));
  assert.throws(() => parseTagConfig({ version: 1, tags: ["a"], subjects: { x: { name: "x", tags: ["b"] } }, class_types: {} }));
});

test("one class can have several tags; unknown subjects are 'inne'", () => {
  assert.deepEqual(classTags(config, ["mat", "geo", "ang"], null), ["ścisłe", "przyrodnicze", "językowe"]);
  assert.deepEqual(classTags(config, ["MAT", "Wł"], null), ["ścisłe", "językowe"]);
  assert.deepEqual(classTags(config, ["hs"], null), ["humanistyczne", "artystyczne"]);
  assert.deepEqual(classTags(config, ["xyz", "pol"], null), ["humanistyczne", "inne"]);
  assert.deepEqual(classTags(config, ["mat"], "sportowy"), ["ścisłe", "sportowe"]);
  assert.deepEqual(classTags(config, null, "mistrzostwa sportowego"), ["sportowe"]);
  assert.deepEqual(classTags(config, null, "ogolnodostepny"), []);
  assert.deepEqual(classTags(EMPTY_TAG_CONFIG, ["mat"], null), ["inne"]);
});

test("tag logic: any / all, and unknown subjects never exclude", () => {
  const tags = ["ścisłe", "językowe"];
  assert.equal(matchesTags([], tags, true, true), true);
  assert.equal(matchesTags(["ścisłe", "przyrodnicze"], tags, true, false), true);
  assert.equal(matchesTags(["ścisłe", "przyrodnicze"], tags, true, true), false);
  assert.equal(matchesTags(["ścisłe", "językowe"], tags, true, true), true);
  assert.equal(matchesTags(["przyrodnicze"], [], false, true), true);
});

test("subject logic: any / all, and unknown subjects never exclude", () => {
  assert.equal(matchesSubjects(["mat", "fiz"], ["mat", "geo"], false), true);
  assert.equal(matchesSubjects(["mat", "fiz"], ["mat", "geo"], true), false);
  assert.equal(matchesSubjects(["mat"], null, true), true);
  assert.equal(matchesSubjects([], ["mat"], true), true);
});
