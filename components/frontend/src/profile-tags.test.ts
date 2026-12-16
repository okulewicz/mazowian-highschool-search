import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import {
  EMPTY_TAG_CONFIG, OTHER_DIRECTION, canonicalSubjects, classTags, languageText, matchesSubjects, matchesTags, parseTagConfig,
} from "./profile-tags.ts";

const config = parseTagConfig(JSON.parse(readFileSync(new URL("../config/profile-tags.json", import.meta.url), "utf8")));

test("the shipped configuration is valid: directions, subject aliases and the profession map", () => {
  assert.equal(config.tags.at(-1), OTHER_DIRECTION);
  for (const id of config.tags) assert.ok(config.labels[id], id);
  // Warsaw abbreviations and Omikron full names resolve to the same codes.
  assert.deepEqual(canonicalSubjects(config, ["mat", "matematyka", "hszt", "historia sztuki", "his", "hisz", "wło", "łac", "biz"]),
    ["mat", "hsz", "his", "hisz", "wlo", "lac", "biz"]);
  assert.deepEqual(canonicalSubjects(config, ["język angielski", "wiedza o społeczeństwie"]), ["ang", "wos"]);
  assert.equal(canonicalSubjects(config, null), null);
});

test("rejects a malformed configuration", () => {
  assert.throws(() => parseTagConfig(null));
  assert.throws(() => parseTagConfig({ version: 1, tags: [], subjects: {} }));
  assert.throws(() => parseTagConfig({ version: 2, subjects: { mat: { name: "matematyka" } }, directions: [{ id: "x", rules: [{ all: ["zzz"] }] }] }));
  assert.throws(() => parseTagConfig({ version: 2, subjects: {}, directions: [{ id: "x" }, { id: "x" }] }));
  assert.throws(() => parseTagConfig({ version: 2, subjects: {}, directions: [{ id: "x" }], professions_map: { Kucharz: ["y"] } }));
});

test("directions come from subject combinations; broad ones only when nothing specific matches", () => {
  assert.deepEqual(classTags(config, ["mat", "fiz", "ang"], null), ["politechniczny", "matematyczny"]);
  assert.deepEqual(classTags(config, ["mat", "fiz"], null, null, "1AB - (O) - mat, fiz (ang - hisz, niem)"), ["politechniczny", "matematyczny"]);
  assert.deepEqual(classTags(config, ["ang", "pol"], null, null, "B1 - artystyczna - ogólnodostępny"), ["artystyczny"]);
  assert.deepEqual(classTags(config, ["mat", "inf", "ang"], null, null, "Klasa MATEX"), ["informatyczny", "matematyczny"]);
  assert.deepEqual(classTags(config, ["ang", "pol"], null, null, "A - Mundurowa"), ["mundurowy"]);
  assert.deepEqual(classTags(config, ["mat", "inf", "ang"], null), ["informatyczny"]);
  assert.deepEqual(classTags(config, ["biol", "chem", "ang"], null), ["medyczny"]);
  assert.deepEqual(classTags(config, ["biologia", "geografia", "język angielski"], null), ["przyrodniczy"]);
  assert.deepEqual(classTags(config, ["mat", "geo", "ang"], null), ["ekonomiczny"]);
  assert.deepEqual(classTags(config, ["biz", "geo", "ang"], null), ["ekonomiczny"]);
  assert.deepEqual(classTags(config, ["mat", "ang"], null), ["matematyczny"]);
  assert.deepEqual(classTags(config, ["pol", "his", "wos"], null), ["humanistyczny", "spoleczny"]);
  assert.deepEqual(classTags(config, ["pol", "ang", "hisz"], null), ["jezykowy"]);
  assert.deepEqual(classTags(config, ["hszt", "pol", "ang"], null), ["humanistyczny", "artystyczny"]);
  assert.deepEqual(classTags(config, ["mat", "fiz", "ang"], "sportowy"), ["politechniczny", "matematyczny", "sportowy"]);
  assert.deepEqual(classTags(config, ["mat", "geo"], "dwujezyczny"), ["ekonomiczny", "jezykowy"]);
});

test("professions use the exact map first, then keywords; unknown stays unknown, known-but-unmatched is 'inny'", () => {
  assert.deepEqual(classTags(config, null, null, "Technik programista"), ["informatyczny"]);
  assert.deepEqual(classTags(config, null, null, "Kucharz"), ["uslugowy"]);
  assert.deepEqual(classTags(config, null, null, "Fryzjer, Sprzedawca"), ["ekonomiczny", "uslugowy"]);
  assert.deepEqual(classTags(config, null, null, "Technik mechanik okrętowy"), ["politechniczny"]);
  assert.deepEqual(classTags(config, null, null, "Wielozawodowa"), [OTHER_DIRECTION]);
  assert.deepEqual(classTags(config, ["xyz"], null), [OTHER_DIRECTION]);
  assert.deepEqual(classTags(config, null, "mistrzostwa sportowego"), ["sportowy"]);
  assert.deepEqual(classTags(config, null, "ogolnodostepny"), []);
  assert.deepEqual(classTags(config, null, null), []);
  assert.deepEqual(classTags(EMPTY_TAG_CONFIG, ["mat"], null), [OTHER_DIRECTION]);
});

test("language tracks become readable; unknown tokens stay as published", () => {
  assert.equal(languageText(config, "ang (K) - niem (P)"), "angielski (kontynuacja), niemiecki (od podstaw)");
  assert.equal(languageText(config, "hisz, niem (P)"), "hiszpański, niemiecki (od podstaw)");
  assert.equal(languageText(config, "ang - xx"), "angielski, xx");
  assert.equal(languageText(config, "ang. - niem. (P)"), "angielski, niemiecki (od podstaw)");
  assert.equal(languageText(config, null), null);
});

test("direction logic: any / all, and an unclassified class is never excluded", () => {
  const tags = ["politechniczny", "sportowy"];
  assert.equal(matchesTags([], tags, true, true), true);
  assert.equal(matchesTags(["politechniczny", "medyczny"], tags, true, false), true);
  assert.equal(matchesTags(["politechniczny", "medyczny"], tags, true, true), false);
  assert.equal(matchesTags(["politechniczny", "sportowy"], tags, true, true), true);
  assert.equal(matchesTags(["medyczny"], [], false, true), true);
});

test("subject logic: any / all, and unknown subjects never exclude", () => {
  assert.equal(matchesSubjects(["mat", "fiz"], ["mat", "geo"], false), true);
  assert.equal(matchesSubjects(["mat", "fiz"], ["mat", "geo"], true), false);
  assert.equal(matchesSubjects(["mat"], null, true), true);
  assert.equal(matchesSubjects([], ["mat"], true), true);
});