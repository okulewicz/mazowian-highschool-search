import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { MAX_COMPARED, compareKey, compareTable, pointsMargin, toggleCompare } from "./compare.ts";
import { parseTagConfig } from "./profile-tags.ts";
import { buildSchools, parseEnvelope } from "./school-classes.ts";
const MISSING = "Oficjalnych progów nie ma - nie znaleziono źródła oficjalnych progów. Znasz je? Zgłoś w issue";

const read = (path: string): unknown => JSON.parse(readFileSync(new URL(path, import.meta.url), "utf8"));
const config = parseTagConfig(read("../config/profile-tags.json"));
const list = buildSchools(
  parseEnvelope(read("../tests/fixtures/schools.synthetic.json"), "schools").records,
  parseEnvelope(read("../tests/fixtures/classes.synthetic.json"), "classes").records, config);
const entry = (schoolId: string, classId: string) => {
  const school = list.find((item) => item.id === schoolId)!;
  return { school, item: school.classes.find((item) => item.id === classId)! };
};
const row = (table: ReturnType<typeof compareTable>, label: string) => table.rows.find((item) => item.label === label)!.cells;

test("selection toggles, is capped and keeps order", () => {
  assert.deepEqual(toggleCompare([], "a"), ["a"]);
  assert.deepEqual(toggleCompare(["a", "b"], "a"), ["b"]);
  const full = Array.from({ length: MAX_COMPARED }, (_, index) => `k${index}`);
  assert.deepEqual(toggleCompare(full, "x"), full);
  assert.equal(compareKey("s", "c"), compareKey("s", "c"));
  assert.notEqual(compareKey("s", "c1"), compareKey("s", "c"));
});

test("side-by-side rows: thresholds with kind, profile, languages, bilingual, seats and commute", () => {
  const first = entry("wola-liceum-testowe-1", "c-1a-2026"), second = entry("wola-liceum-testowe-1", "c-1b-2026");
  const table = compareTable([{ ...first, travel: { minutes: 40 } }, second]);
  assert.equal(table.headers.length, 2);
  assert.deepEqual(row(table, "Szkoła"), ["Liceum Testowe nr 1", "Liceum Testowe nr 1"]);
  assert.equal(row(table, "Próg")[0], "Próg zakwalifikowanych 2026: min 150,5, mediana 171,25, max 190 (skala 200 pkt).");
  assert.equal(row(table, "Próg")[1], MISSING);
  assert.deepEqual(row(table, "Przedmioty rozszerzone / zawód"), ["matematyka, geografia, j. angielski", "biologia, chemia, j. angielski"]);
  assert.deepEqual(row(table, "Język"), ["angielski, niemiecki", "angielski, hiszpański"]);
  assert.deepEqual(row(table, "Klasa dwujęzyczna"), ["nie", "tak (hiszpański)"]);
  assert.deepEqual(row(table, "Miejsca"), ["32", "16"]);
  assert.deepEqual(row(table, "Kierunek"), ["ekonomiczny", "medyczny, jezykowy"]);
  assert.deepEqual(row(table, "Profil szkoły"), ["za mało progów, by ocenić", "za mało progów, by ocenić"]);
  assert.equal(table.rows.some((item) => item.label === "Twoje punkty a próg"), false);
  assert.deepEqual(row(table, "Dojazd"), ["Dojazd (szacunek OTP): 40 min.", "Dojazd: nie obliczono."]);
  assert.match(row(table, "Źródło danych")[0], /^Źródło: synthetic-fixture \(dane syntetyczne\), pobrano 2026-12-13T10:00:00Z\.$/);
  assert.match(row(table, "Źródło danych")[1], /^Źródło: synthetic-fixture \(dane syntetyczne\), pobrano /);
});

test("a class without source metadata says so instead of guessing", () => {
  const bare = list.flatMap((school) => school.classes.map((item) => ({ school, item }))).find(({ item }) => item.source === null)!;
  assert.equal(row(compareTable([bare]), "Źródło danych")[0], "Źródło: brak danych, data pobrania: brak danych.");
});

test("unknown values say so and a published 0 is never shown", () => {
  const table = compareTable([entry("mokotow-technikum-testowe-2", "c-tech-2026")]);
  assert.equal(row(table, "Próg")[0], MISSING);
  assert.equal(row(table, "Kierunek")[0], "informatyczny");
  assert.equal(row(table, "Przedmioty rozszerzone / zawód")[0], "Technik programista");
  assert.equal(row(compareTable([entry("ursynow-branzowa-testowa-3", "c-bs-2026")]), "Przedmioty rozszerzone / zawód")[0], "Kucharz");
  assert.ok(!row(table, "Próg")[0].includes(" 0"));
});

test("warns about mixed threshold kinds and years and unverified data", () => {
  const qualified = entry("wola-liceum-testowe-1", "c-1a-2026");
  const admitted = { ...entry("unknown-school-9", "c-orphan-2026") };
  admitted.item = { ...admitted.item, threshold: { ...admitted.item.threshold, kind: "przyjeci", year: "2025" } };
  const warnings = compareTable([qualified, admitted]).warnings.join(" | ");
  assert.match(warnings, /zakwalifikowanych i przyjętych/);
  assert.match(warnings, /różnych lat/);
  assert.match(warnings, /niezweryfikowana/);
  assert.deepEqual(compareTable([qualified]).warnings, []);
  const mixedWithoutNumbers = compareTable([qualified, entry("mokotow-technikum-testowe-2", "c-tech-2026")]).warnings.join(" | ");
  assert.match(mixedWithoutNumbers, /zakwalifikowanych i przyjętych/);
});

test("the user's points are shown against last round's minimum, never as a prediction", () => {
  const { school, item } = entry("wola-liceum-testowe-1", "c-1a-2026");
  assert.equal(pointsMargin(null, item), null);
  assert.equal(pointsMargin(160, item), "9,5 pkt powyżej zeszłorocznego minimum");
  assert.equal(pointsMargin(140, item), "10,5 pkt poniżej zeszłorocznego minimum");
  assert.equal(pointsMargin(140, entry("wola-liceum-testowe-1", "c-1b-2026").item), "brak progu do porównania");
  const table = compareTable([{ school, item }], { myPoints: 160, labels: { ekonomiczny: "Ekonomiczny" }, profiles: new Map([[school.id, "wyrównany"]]) });
  assert.deepEqual(row(table, "Twoje punkty a próg"), ["9,5 pkt powyżej zeszłorocznego minimum"]);
  assert.deepEqual(row(table, "Kierunek"), ["Ekonomiczny"]);
  assert.deepEqual(row(table, "Profil szkoły"), ["wyrównany"]);
});