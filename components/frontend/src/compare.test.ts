import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { compareKey, compareTable, pointsMargin, scoreStyle, toggleCompare } from "./compare.ts";
import { parseTagConfig } from "./profile-tags.ts";
import { buildSchools, parseEnvelope, type Threshold } from "./school-classes.ts";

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

test("selection toggles without a fixed limit and keeps order", () => {
  assert.deepEqual(toggleCompare([], "a"), ["a"]);
  assert.deepEqual(toggleCompare(["a", "b"], "a"), ["b"]);
  const selected = Array.from({ length: 20 }, (_, index) => `k${index}`);
  assert.deepEqual(toggleCompare(selected, "x"), [...selected, "x"]);
  assert.equal(compareKey("s", "c"), compareKey("s", "c"));
  assert.notEqual(compareKey("s", "c1"), compareKey("s", "c"));
});

test("side-by-side rows: thresholds with kind, profile, languages, bilingual, seats and commute", () => {
  const first = entry("wola-liceum-testowe-1", "c-1a-2026"), second = entry("wola-liceum-testowe-1", "c-1b-2026");
  const table = compareTable([{ ...first, travel: { transit: { minutes: 40 }, bike: { minutes: 20 } } }, second]);
  assert.equal(table.headers.length, 2);
  assert.deepEqual(row(table, "Szkoła"), ["Liceum Testowe nr 1", "Liceum Testowe nr 1"]);
  assert.deepEqual(row(table, "Próg min"), ["150,5", "—"]);
  assert.deepEqual(row(table, "Próg med"), ["171,25", "—"]);
  assert.deepEqual(row(table, "Próg max"), ["190", "—"]);
  assert.equal(table.rows.some((item) => item.label === "Próg"), false);
  assert.equal(table.missingThreshold, true);
  assert.deepEqual(table.notes, ["Rodzaj progu: zakwalifikowanych (kolumna 1)."]);
  assert.deepEqual(row(table, "Przedmioty rozszerzone / zawód"), ["matematyka, geografia, j. angielski", "biologia, chemia, j. angielski"]);
  assert.deepEqual(row(table, "Język"), ["angielski\nniemiecki", "angielski\nhiszpański (wiodący w klasie dwujęzycznej)"]);
  assert.deepEqual(row(table, "Klasa dwujęzyczna"), ["nie", "tak"]);
  assert.deepEqual(row(table, "Miejsca"), ["32", "16"]);
  assert.deepEqual(row(table, "Kierunek"), ["ekonomiczny", "medyczny, jezykowy"]);
  assert.deepEqual(row(table, "Profil szkoły"), ["za mało progów, by ocenić", "za mało progów, by ocenić"]);
  assert.equal(table.rows.some((item) => item.label === "Twoje punkty a próg"), false);
  assert.deepEqual(row(table, "Dojazd komunikacją"), ["40 min", "nie obliczono"]);
  assert.deepEqual(row(table, "Dojazd rowerem"), ["20 min", "nie obliczono"]);
  assert.match(row(table, "Źródło danych")[0], /^Źródło: synthetic-fixture \(dane syntetyczne\), pobrano 2026-12-13T10:00:00Z\.$/);
  assert.match(row(table, "Źródło danych")[1], /^Źródło: synthetic-fixture \(dane syntetyczne\), pobrano /);
});

test("language rows normalize Warsaw source prefixes and track notation without dropping unknown tokens", () => {
  const schoolId = "wola-liceum-testowe-1";
  const [school] = buildSchools([{ school_id: schoolId, school_type: "technikum" }], [
    { school_id: schoolId, class_id: "a", class_code: "A", language_track_raw: "ang (K) - język niem (P) - xx" },
    { school_id: schoolId, class_id: "b", class_code: "B", language_track_raw: "jęz. niemiecki", bilingual_language: "język niemiecki" },
    { school_id: schoolId, class_id: "c", class_code: "C", language_track_raw: "Technik informatyk/jęz. angielski" },
    { school_id: schoolId, class_id: "d", class_code: "D", language_track_raw: "ang. - niem.", bilingual_language: "ang. - niem." },
  ], config);
  assert.deepEqual(row(compareTable(school.classes.map((item) => ({ school, item }))), "Język"), [
    "angielski (kontynuacja)\nniemiecki (od podstaw)\nxx",
    "niemiecki (wiodący w klasie dwujęzycznej)",
    "angielski",
    "angielski (wiodący w klasie dwujęzycznej)\nniemiecki",
  ]);
});

test("commute rows keep route outcomes separate and label a walking fallback", () => {
  const first = entry("wola-liceum-testowe-1", "c-1a-2026");
  const missing = entry("mokotow-technikum-testowe-2", "c-tech-2026");
  const table = compareTable([
    { ...first, travel: { transit: { minutes: 34, onFootOnly: true }, bike: { status: "noroute" } } },
    { ...first, travel: { transit: { status: "error" } } },
    missing,
  ]);
  assert.deepEqual(row(table, "Dojazd komunikacją"), ["34 min (tylko pieszo)", "błąd wyznaczania trasy", "brak lokalizacji"]);
  assert.deepEqual(row(table, "Dojazd rowerem"), ["brak trasy", "nie obliczono", "brak lokalizacji"]);
});

test("a class without source metadata says so instead of guessing", () => {
  const bare = list.flatMap((school) => school.classes.map((item) => ({ school, item }))).find(({ item }) => item.source === null)!;
  assert.equal(row(compareTable([bare]), "Źródło danych")[0], "Źródło: brak danych, data pobrania: brak danych.");
});

test("unknown values say so and a published 0 is never shown", () => {
  const table = compareTable([entry("mokotow-technikum-testowe-2", "c-tech-2026")]);
  assert.deepEqual(table.rows.filter((item) => item.label.startsWith("Próg")).map((item) => item.cells[0]), ["—", "—", "—"]);
  assert.equal(table.missingThreshold, true);
  assert.equal(row(table, "Kierunek")[0], "informatyczny");
  assert.equal(row(table, "Przedmioty rozszerzone / zawód")[0], "Technik programista");
  assert.equal(row(compareTable([entry("ursynow-branzowa-testowa-3", "c-bs-2026")]), "Przedmioty rozszerzone / zawód")[0], "Kucharz");
  assert.ok(table.rows.every((item) => !item.cells.includes("0")));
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
const withThreshold = (patch: Partial<Threshold>) => {
  const base = entry("wola-liceum-testowe-1", "c-1a-2026");
  return { ...base, item: { ...base.item, threshold: { ...base.item.threshold, ...patch } } };
};
const thresholdCells = (table: ReturnType<typeof compareTable>) =>
  table.rows.filter((item) => item.label.startsWith("Próg ")).map((item) => [item.label, item.cells, item.scores]);

test("threshold rows: min, med and max numbers only, missing max is a dash, never 0", () => {
  const onlyMin = entry("unknown-school-9", "c-orphan-2026");
  assert.deepEqual(thresholdCells(compareTable([entry("wola-liceum-testowe-1", "c-1a-2026"), onlyMin])), [
    ["Próg min", ["150,5", "140"], [150.5, 140]],
    ["Próg med", ["171,25", "—"], [171.25, null]],
    ["Próg max", ["190", "—"], [190, null]],
  ]);
});

test("an asterisk marks source notes, per statistic when the note names it, with a footnote", () => {
  const table = compareTable([withThreshold({ note: "max: Laureat" }), entry("wola-liceum-testowe-1", "c-1c-2026")]);
  assert.deepEqual(thresholdCells(table).map(([, cells]) => cells), [["150,5", "—*"], ["171,25", "—*"], ["190*", "—*"]]);
  assert.deepEqual(table.notes, [
    "Rodzaj progu: zakwalifikowanych (kolumna 1).",
    "* Kolumna 1 (Liceum Testowe nr 1: 1A - (O) - mat, geo, ang (ang - niem)): uwaga ze źródła: max: Laureat.",
    "* Kolumna 2 (Liceum Testowe nr 1: 1C - (S) - mat, fiz, ang): uwaga ze źródła: Laureat.",
  ]);
});

test("values above the 200-point scale keep their raw numbers and note but are not coloured as comparable", () => {
  const table = compareTable([withThreshold({ min: 590, median: 670, max: 830, scale: null, note: "powyżej 200 pkt: skala nieznana" })]);
  assert.deepEqual(thresholdCells(table), [
    ["Próg min", ["590*"], [null]], ["Próg med", ["670*"], [null]], ["Próg max", ["830*"], [null]],
  ]);
  assert.match(table.notes.join(" "), /powyżej 200 pkt: skala nieznana/);
  assert.deepEqual(thresholdCells(compareTable([withThreshold({ max: 205 })]))[2], ["Próg max", ["205"], [205]]);
});

test("older and unknown-year thresholds stay visible and are marked in the yearless rows", () => {
  const old = withThreshold({ year: "2025", min: 120, median: 150, max: 180 });
  const unknownYear = withThreshold({ year: null, min: 130, median: null, max: 160 });
  const table = compareTable([entry("wola-liceum-testowe-1", "c-1a-2026"), old, unknownYear]);
  assert.deepEqual(thresholdCells(table), [
    ["Próg min", ["150,5", "120*", "130*"], [150.5, 120, 130]],
    ["Próg med", ["171,25", "150*", "—"], [171.25, 150, null]],
    ["Próg max", ["190", "180*", "160*"], [190, 180, 160]],
  ]);
  assert.match(table.notes[1], /^\* Kolumna 2 .*próg z roku 2025 jest starszy od najnowszego dostępnego w porównaniu; wartości pokazano/);
  assert.match(table.notes[2], /^\* Kolumna 3 .*rok progu jest nieznany; pokazano wartości/);
  assert.equal(compareTable([withThreshold({ year: "2025" })]).rows.some((item) => item.label === "Próg min"), true);
});

test("year formats for the same intake cycle are not marked as older", () => {
  const shortCycle = withThreshold({ year: "2025/26", min: 125, median: null, max: null });
  const singleYear = withThreshold({ year: "2025", min: 130, median: null, max: null });
  const olderCycle = withThreshold({ year: "2024/2025", min: 110, median: null, max: null });
  const table = compareTable([shortCycle, singleYear, olderCycle]);
  assert.deepEqual(thresholdCells(table)[0], ["Próg min", ["125", "130", "110*"], [125, 130, 110]]);
  assert.match(table.warnings.join(" "), /różnych lat/);
  assert.match(table.notes.join(" "), /2024\/2025 jest starszy/);
});

test("older non-archive values with an unknown scale stay raw and uncoloured", () => {
  const newest = withThreshold({ year: "2026", min: 150, scale: 200 });
  const older = withThreshold({ year: "2025", min: 120, scale: null });
  const table = compareTable([newest, older]);
  assert.deepEqual(thresholdCells(table)[0], ["Próg min", ["150", "120*"], [150, null]]);
  assert.match(table.notes.join(" "), /Kolumna 2 .*skala nieznana lub nieporównywalna.*bez przeliczenia ani koloru porównawczego/);
  assert.match(table.warnings.join(" "), /Skala starszych lub nieznanych progów.*nie są kolorowane/);
});

test("Piaseczno archive comparisons show the full cycle and leave unknown-scale values uncoloured", () => {
  const [school] = buildSchools([{ school_id: "archive-school", name: "LO", city: "Piaseczno" }], [{
    school_id: "archive-school", class_id: "archive", school_year: "2024/2025", id_status: "confirmed",
    min_points: 120, points_year: 2024, points_kind: "zakwalifikowani", points_scale: null,
    source: "piaseczno-thresholds-county", source_kind: "official_public",
  }]);
  const table = compareTable([{ school, item: school.historicalClasses[0] }]);
  assert.deepEqual(thresholdCells(table), [
    ["Próg min", ["120"], [null]],
    ["Próg med", ["—"], [null]],
    ["Próg max", ["—"], [null]],
  ]);
  assert.match(table.warnings.join(" "), /surowe wartości nie są przeliczane ani kolorowane/);
});

test("a selected Piaseczno archive stays separate and visible beside a newer Warsaw class", () => {
  const warsaw = entry("wola-liceum-testowe-1", "c-1a-2026");
  const [piaseczno] = buildSchools([{ school_id: "piaseczno-archive", name: "LO Piaseczno", city: "Piaseczno" }], [{
    school_id: "piaseczno-archive", class_id: "current", school_year: "2026/2027", id_status: "confirmed",
    class_code: "A", min_points: null,
  }, {
    school_id: "piaseczno-archive", class_id: "archive", school_year: "2024/2025", id_status: "confirmed",
    min_points: 120, points_year: 2024, points_kind: "zakwalifikowani", points_scale: null,
    source: "piaseczno-thresholds-county", source_kind: "official_public",
  }]);
  const selectedArchive = piaseczno.historicalClasses[0];
  const table = compareTable([warsaw, { school: piaseczno, item: selectedArchive }]);
  assert.deepEqual(thresholdCells(table), [
    ["Próg min", ["150,5", "120*"], [150.5, null]],
    ["Próg med", ["171,25", "—"], [171.25, null]],
    ["Próg max", ["190", "—"], [190, null]],
  ]);
  assert.equal(piaseczno.classes[0].threshold.min, null);
  assert.equal(selectedArchive.schoolYear, "2024/2025");
  assert.match(table.notes.join(" "), /2024\/2025 jest starszy/);
  assert.match(table.warnings.join(" "), /różnych lat/);
  assert.match(table.warnings.join(" "), /skala archiwalnych progów/i);
});

test("all historical sources use the full cycle and do not compare or colour unknown-scale values", () => {
  const [school] = buildSchools([{ school_id: "other-archive-school", name: "LO" }], [{
    school_id: "other-archive-school", class_id: "current", school_year: "2026/2027", id_status: "confirmed",
    class_code: "A", min_points: null,
  }, {
    school_id: "other-archive-school", class_id: "other-archive", school_year: "2025/2026", id_status: "confirmed",
    min_points: 120, points_year: 2025, points_kind: "zakwalifikowani", points_scale: null,
    source: "other-official-archive", source_kind: "official_public",
  }]);
  const table = compareTable([{ school, item: school.historicalClasses[0] }], { myPoints: 150 });
  assert.deepEqual(thresholdCells(table), [
    ["Próg min", ["120"], [null]],
    ["Próg med", ["—"], [null]],
    ["Próg max", ["—"], [null]],
  ]);
  assert.deepEqual(row(table, "Twoje punkty a próg"), ["brak progu do porównania"]);
  assert.match(table.warnings.join(" "), /Skala archiwalnych progów nie jest potwierdzona/);
});

test("historical point margins require a known threshold kind", () => {
  const [school] = buildSchools([{ school_id: "unknown-kind-school", name: "LO" }], [{
    school_id: "unknown-kind-school", class_id: "current", school_year: "2026/2027", id_status: "confirmed",
    class_code: "A", min_points: null,
  }, {
    school_id: "unknown-kind-school", class_id: "unknown-kind-archive", school_year: "2025/2026", id_status: "confirmed",
    min_points: 120, points_year: 2025, points_kind: null, points_scale: 200,
    source: "other-official-archive", source_kind: "official_public",
  }]);
  const table = compareTable([{ school, item: school.historicalClasses[0] }], { myPoints: 150 });
  assert.deepEqual(row(table, "Twoje punkty a próg"), ["brak progu do porównania"]);
});

test("colours: black below 100, soft green at 100, yellow at 150, red from 200 (clamped)", () => {
  assert.deepEqual(scoreStyle(99.9), { color: "#000000", background: null });
  assert.deepEqual(scoreStyle(100), { color: "hsl(130 65% 22%)", background: "hsl(130 75% 87%)" });
  assert.deepEqual(scoreStyle(150), { color: "hsl(50 65% 22%)", background: "hsl(50 75% 87%)" });
  assert.deepEqual(scoreStyle(200), { color: "hsl(0 65% 22%)", background: "hsl(0 75% 87%)" });
  assert.deepEqual(scoreStyle(250), scoreStyle(200));
});