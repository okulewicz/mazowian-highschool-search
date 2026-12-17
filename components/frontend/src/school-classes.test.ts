import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { parseTagConfig } from "./profile-tags.ts";
import {
  NO_FILTERS, REPORT_URL, buildSchools, comparableHistoricalThresholds, compareClassThresholds, filterSchools, historicalThresholdFilter, isApproximate,
  isMissingThreshold, parseEnvelope, safeUrl, sortSchools, thresholdRange, thresholdText, travelBurden, travelMinutes, travelText,
} from "./school-classes.ts";
import { groupMapSchools } from "./school-map.ts";

const read = (path: string): unknown => JSON.parse(readFileSync(new URL(path, import.meta.url), "utf8"));
const schoolsFile = read("../tests/fixtures/schools.synthetic.json");
const classesFile = read("../tests/fixtures/classes.synthetic.json");
const tagConfig = parseTagConfig(read("../config/profile-tags.json"));
const schemaDir = "../../school-data-format/schemas/";

function schools() {
  return buildSchools(parseEnvelope(schoolsFile, "schools").records, parseEnvelope(classesFile, "classes").records, tagConfig);
}
const ids = (list: { id: string }[]) => list.map((item) => item.id).sort();

test("compared classes are ordered by their own threshold range", () => {
  const t = (min: number | null, max: number | null) => ({ min, max, median: null, note: null, kind: null, year: null, scale: null });
  const bh = t(160, 174), f = t(130, 168), none = t(null, null);
  const order = (key: "threshold-desc" | "threshold-asc") =>
    [["f", f], ["none", none], ["bh", bh]].sort((a, b) => compareClassThresholds(a[1] as ReturnType<typeof t>, b[1] as ReturnType<typeof t>, key)).map((x) => x[0]);
  assert.deepEqual(order("threshold-desc"), ["bh", "f", "none"]);
  assert.deepEqual(order("threshold-asc"), ["f", "bh", "none"]);
});

test("fixtures use only enum values and fields declared by the schemas", () => {
  for (const [file, name, def] of [[classesFile, "classes", "class"], [schoolsFile, "schools", "school"]] as const) {
    const schema = read(`${schemaDir}${name}.schema.json`) as { $defs: Record<string, { required: string[]; properties: Record<string, { enum?: unknown[] }> }> };
    const { required, properties } = schema.$defs[def];
    for (const record of (file as { records: Record<string, unknown>[] }).records) {
      if (record.school_id === "") continue;
      for (const key of required) assert.ok(key in record, `${name}: missing ${key}`);
      for (const [key, value] of Object.entries(record)) {
        if (key === "unknown_future_field") continue;
        assert.ok(key in properties, `${name}: ${key} not in schema`);
        const allowed = properties[key].enum;
        if (allowed) assert.ok(allowed.includes(value), `${name}.${key}=${String(value)}`);
      }
    }
  }
});

test("rejects unsupported schema versions and counts invalid records", () => {
  assert.throws(() => parseEnvelope({ schema_version: 2, records: [] }, "classes"), /wersja schematu/);
  assert.throws(() => parseEnvelope([], "classes"), /nieprawidłowy/);
  const envelope = parseEnvelope(classesFile, "classes");
  assert.equal(envelope.skipped, 1);
  assert.equal(envelope.records.length, 8);
});

test("joins classes to schools, keeps only the newest school year and flags unverified ids", () => {
  const list = schools();
  const wola = list.find((school) => school.id === "wola-liceum-testowe-1")!;
  assert.deepEqual(ids(wola.classes), ["c-1a-2026", "c-1b-2026", "c-1c-2026"]);
  assert.equal(wola.schoolType, "liceum");
  assert.equal(wola.provisional, false);
  const technikum = list.find((school) => school.id === "mokotow-technikum-testowe-2")!;
  assert.equal(technikum.provisional, true);
  assert.equal(technikum.classes[0].profile, "Technik programista");
  const orphan = list.find((school) => school.id === "unknown-school-9")!;
  assert.equal(orphan.knownSchool, false);
  assert.equal(orphan.name, "unknown-school-9");
});

test("keeps verified historical thresholds separate from the current offer and filters", () => {
  const school = { school_id: "school", flags: [] };
  const current = { school_id: "school", school_year: "2026/2027", class_id: "current", id_status: "confirmed" };
  const historic = { ...current, school_year: "2025/2026", class_id: "historic", points_year: 2025,
    min_points: 125, source_kind: "official_public", points_kind: "przyjeci", source_url: "https://example.org/cutoffs" };
  const [result] = buildSchools([school], [current, historic,
    { ...historic, class_id: "unverified", id_status: "provisional" },
    { ...historic, class_id: "unofficial", source_kind: "synthetic" },
    { ...historic, class_id: "unknown", min_points: 0 },
  ]);
  assert.deepEqual(result.classes.map((item) => item.id), ["current"]);
  assert.deepEqual(result.historicalClasses.map((item) => item.id), ["historic"]);
  assert.equal(thresholdText(result.historicalClasses[0].threshold), "Próg przyjętych 2025: min 125.");
  assert.equal(result.historicalClasses[0].sourceUrl, "https://example.org/cutoffs");
  assert.deepEqual(filterSchools([result], { ...NO_FILTERS, hideNoThreshold: true }), []);
});

test("outside Warsaw the city stands in for the district", () => {
  const classes = [{ class_id: "p-1", school_id: "piaseczno-lo", school_year: "2026/2027", id_status: "confirmed", class_label_raw: "a" }];
  const [piaseczno] = buildSchools([{ school_id: "piaseczno-lo", name: "LO", city: "Piaseczno", district: null }], classes);
  const [warszawa] = buildSchools([{ school_id: "wola-lo", name: "LO", city: "Warszawa", district: "Wola" }], [{ ...classes[0], school_id: "wola-lo" }]);
  const [bare] = buildSchools([{ school_id: "x", name: "LO", city: "Warszawa", district: null }], [{ ...classes[0], school_id: "x" }]);
  assert.equal(piaseczno.district, "Piaseczno");
  assert.equal(warszawa.district, "Wola");
  assert.equal(bare.district, null);
});

test("the raw class label adds directions through the class view (#166)", () => {
  const base = { school_id: "s", school_year: "2026/2027", id_status: "confirmed", extended_subjects: ["ang", "pol"] };
  const [school] = buildSchools([{ school_id: "s", name: "LO", city: "Piaseczno" }], [
    { ...base, class_id: "b1", class_label_raw: "B1 - artystyczna - ogólnodostępny" },
    { ...base, class_id: "plain", class_label_raw: "C1 - ogólna" },
  ], tagConfig);
  const tags = Object.fromEntries(school.classes.map((cls) => [cls.id, cls.tags]));
  assert.deepEqual(tags.b1, ["artystyczny"]);
  assert.deepEqual(tags.plain, ["inny"]);
});

test("groups mapped schools only by a complete shared address", () => {
  const rows = [
    { school_id: "lo", school_type: "LO", city: "Warszawa", street: "Przykładowa", number: "1", lat: 52.2, lon: 21, geocode_precision: "poi" },
    { school_id: "tech", school_type: "technikum", city: "WARSZAWA", street: "przykladowa", number: "1", lat: null, lon: null },
    { school_id: "trade", school_type: "branzowa I stopnia", city: "Warszawa", street: "Przykładowa", number: "1", lat: 52.21, lon: 21.01 },
    { school_id: "unknown", city: "Warszawa", street: "Przykładowa", number: "1", lat: null, lon: null },
    { school_id: "missing", school_type: "LO", city: "Warszawa", street: "Przykładowa", lat: 52.2, lon: 21 },
    { school_id: "missing2", school_type: "LO", city: "Warszawa", street: "Przykładowa", lat: 52.2, lon: 21 },
    { school_id: "elsewhere", school_type: "LO", city: "Radom", street: "Przykładowa", number: "1", lat: 51.4, lon: 21.1 },
  ];
  const views = buildSchools(rows, rows.map((row) => ({ school_id: row.school_id, class_id: row.school_id })));
  const groups = groupMapSchools(views.map((view) => ({
    id: view.id, name: view.name, detail: "", schoolType: view.schoolType, locationKey: view.locationKey,
    latitude: view.lat, longitude: view.lon, precision: view.precision,
  })));
  const combined = groups.find((group) => group.items.some((item) => item.id === "tech"))!;
  assert.deepEqual(combined.types, ["liceum", "technikum", "branzowa", "unknown"]);
  assert.deepEqual(ids(combined.items), ["lo", "tech", "trade", "unknown"]);
  assert.deepEqual([combined.latitude, combined.longitude], [52.2, 21]);
  assert.equal(groups.length, 4);
});

test("archive sources are never current, even with no offer or an offer of the same year", () => {
  const school = { school_id: "s", city: "Piaseczno" };
  const archive = {
    school_id: "s", class_id: "archive", school_year: "2025/2026", id_status: "confirmed",
    source: "piaseczno-thresholds-school-2025-2026", source_kind: "official_public", min_points: 125,
  };
  const [archiveOnly] = buildSchools([school], [archive]);
  assert.deepEqual(archiveOnly.classes, []);
  assert.deepEqual(ids(archiveOnly.historicalClasses), ["archive"]);
  assert.deepEqual(ids(filterSchools([archiveOnly], { ...NO_FILTERS, district: "Piaseczno" })), ["s"]);
  assert.deepEqual(ids(filterSchools([archiveOnly], { ...NO_FILTERS, myPoints: 150 })), ["s"]);
  assert.equal(historicalThresholdFilter(archiveOnly, 150).state, "unknown");

  const offer = { ...archive, class_id: "offer", source: "omikron-powiat-piaseczynski-2025-2026", min_points: null };
  const [both] = buildSchools([school], [offer, archive]);
  assert.deepEqual(ids(both.classes), ["offer"]);
  assert.deepEqual(ids(both.historicalClasses), ["archive"]);
});

test("the newest comparable archive filters the school without assigning its threshold to current classes", () => {
  const school = { school_id: "s", city: "Piaseczno" };
  const current = { school_id: "s", class_id: "offer", school_year: "2026/2027", id_status: "confirmed",
    min_points: null, points_scale: null };
  const archive = (id: string, schoolYear: string, min: number, kind: "zakwalifikowani" | "przyjeci") => ({
    school_id: "s", class_id: id, school_year: schoolYear, id_status: "confirmed", min_points: min, points_year: Number(schoolYear.slice(0, 4)),
    points_kind: kind, points_scale: 200, source: `piaseczno-thresholds-${id}`, source_kind: "official_public",
  });
  const [result] = buildSchools([school], [
    current,
    archive("older", "2024/2025", 100, "zakwalifikowani"),
    archive("latest-qualified", "2025/2026", 170, "zakwalifikowani"),
    archive("latest-admitted", "2025/2026", 130, "przyjeci"),
  ]);
  assert.equal(historicalThresholdFilter(result, 129).state, "no-match");
  assert.deepEqual(filterSchools([result], { ...NO_FILTERS, myPoints: 129 }), []);
  const [matched] = filterSchools([result], { ...NO_FILTERS, myPoints: 130 });
  assert.deepEqual(matched.classes.map((item) => item.id), ["offer"]);
  assert.deepEqual(matched.historicalClasses.map((item) => item.id), ["latest-qualified", "latest-admitted", "older"]);
});

test("unknown-scale archive thresholds filter approximately without changing archived data", () => {
  const archive = {
    school_id: "s", class_id: "archive", school_year: "2024/2025", id_status: "confirmed",
    min_points: 120, max_points: 150, points_year: 2024, points_kind: "zakwalifikowani", points_scale: null,
    source: "piaseczno-thresholds-county", source_kind: "official_public", source_url: "https://example.org/archive",
  };
  const [school] = buildSchools([{ school_id: "s", city: "Piaseczno" }], [archive]);
  assert.equal(historicalThresholdFilter(school, 100).state, "no-match");
  assert.equal(historicalThresholdFilter(school, 100).hasUnknownScale, true);
  assert.deepEqual(filterSchools([school], { ...NO_FILTERS, myPoints: 100 }), []);
  assert.deepEqual(filterSchools([school], { ...NO_FILTERS, myPoints: 120 }).map((item) => item.id), ["s"]);
  assert.equal(school.historicalClasses[0].threshold.scale, null);
  assert.equal(school.historicalClasses[0].sourceUrl, "https://example.org/archive");
  assert.equal(thresholdText(school.historicalClasses[0].threshold, school.historicalClasses[0].schoolYear, true),
    "Próg zakwalifikowanych 2024/2025: min 120, max 150 (skala nieznana; ewentualny filtr orientacyjny bez przeliczania).");
});

test("Piaseczno admitted minima use the newest cycle, keeping multiple records and non-comparable scales", () => {
  const base = { school_id: "s", id_status: "confirmed", source_kind: "official_public" };
  const [school] = buildSchools([{ school_id: "s", city: "Piaseczno" }], [
    { ...base, class_id: "offer", school_year: "2026/2027", class_label_raw: "Nowa klasa", min_points: null },
    { ...base, class_id: "old", school_year: "2024/2025", points_year: 2024, points_kind: "zakwalifikowani",
      min_points: 100, points_scale: null, source: "piaseczno-thresholds-county-2024-2025" },
    ...[["programista", 167.7], ["informatyk", 156.8]].map(([label, points]) => ({
      ...base, class_id: label, class_label_raw: `Technik ${label}`, school_year: "2025/2026",
      points_year: 2025, points_kind: "przyjeci", min_points: points, points_scale: null,
      source: "piaseczno-thresholds-school-2025-2026",
    })),
    { ...base, class_id: "unknown-kind", class_label_raw: "Bez rodzaju", school_year: "2025/2026",
      min_points: 300, points_year: 2025, points_scale: null },
    { ...base, class_id: "other-scale", class_label_raw: "Inna skala", school_year: "2025/2026",
      min_points: 400, points_year: 2025, points_kind: "przyjeci", points_scale: 300 },
    { ...base, class_id: "no-minimum", class_label_raw: "Bez minimum", school_year: "2025/2026",
      min_points: null, points_year: 2025, points_kind: "przyjeci", points_scale: 200 },
  ]);
  const comparable = comparableHistoricalThresholds(school);
  assert.deepEqual(comparable.map((item) => item.threshold.min).sort((a, b) => a! - b!), [156.8, 167.7]);
  assert.deepEqual(thresholdRange(comparable), { lo: 156.8, hi: 167.7 });
  assert.equal(historicalThresholdFilter(school, 156).state, "unknown");
  assert.equal(historicalThresholdFilter(school, 156.8).state, "match");
  assert.deepEqual(filterSchools([school], { ...NO_FILTERS, myPoints: 156 }).map((item) => item.id), ["s"]);
  assert.equal(filterSchools([school], { ...NO_FILTERS, myPoints: 156.8 })[0].classes[0].threshold.min, null);
  assert.deepEqual(school.historicalClasses.filter((item) => item.schoolYear === "2025/2026").map((item) => item.threshold.scale),
    [null, null, null, 300]);
  assert.equal(school.classes[0].threshold.min, null);
  const [warsawLow, warsawHigh] = buildSchools([{ school_id: "warsaw-low", city: "Warszawa" }, { school_id: "warsaw-high", city: "Warszawa" }], [
    { school_id: "warsaw-low", class_id: "current", school_year: "2026/2027", id_status: "confirmed",
      min_points: 150, points_year: 2026, points_kind: "zakwalifikowani", points_scale: 200 },
    { school_id: "warsaw-high", class_id: "current", school_year: "2026/2027", id_status: "confirmed",
      min_points: 200, points_year: 2026, points_kind: "zakwalifikowani", points_scale: 200 },
  ]);
  assert.deepEqual(sortSchools([school, warsawLow, warsawHigh], "threshold-asc").map((item) => item.id),
    ["warsaw-low", "s", "warsaw-high"]);
  assert.deepEqual(sortSchools([school, warsawLow, warsawHigh], "threshold-desc").map((item) => item.id),
    ["warsaw-high", "s", "warsaw-low"]);
  const unknownKind = { ...school.historicalClasses[0], threshold: { ...school.historicalClasses[0].threshold, kind: null } };
  const otherScale = { ...unknownKind, threshold: { ...unknownKind.threshold, kind: "przyjeci" as const, scale: 250 } };
  assert.equal(historicalThresholdFilter({ ...school, historicalClasses: [unknownKind] }, 1).state, "unknown");
  assert.equal(historicalThresholdFilter({ ...school, historicalClasses: [otherScale] }, 1).state, "unknown");
  assert.equal(historicalThresholdFilter({ ...school, historicalClasses: [school.historicalClasses[1], otherScale] }, 1).state, "unknown");
});

test("shows profile, language and bilingual information", () => {
  const wola = schools().find((school) => school.id === "wola-liceum-testowe-1")!;
  const [general, bilingual] = wola.classes;
  assert.equal(general.profile, "matematyka, geografia, j. angielski");
  assert.deepEqual(general.subjectCodes, ["mat", "geo", "ang"]);
  assert.equal(general.languages, "angielski, niemiecki");
  assert.equal(bilingual.languages, "angielski, hiszpański");
  assert.equal(bilingual.bilingual, true);
  assert.equal(bilingual.bilingualLanguage, "hiszpański");
  assert.equal(general.bilingual, false);
  assert.equal(bilingual.groups, 0.5);
  const [arrayOnly] = buildSchools([], [{ school_id: "x", class_id: "c", school_year: "2026/2027", languages: ["ang", "niem"] }], tagConfig);
  assert.equal(arrayOnly.classes[0].languages, "angielski, niemiecki");
});

test("per-class rows replace the aggregate plan rows of the same year, which are summarised", () => {
  const base = { school_id: "s", school_year: "2026/2027", id_status: "confirmed" };
  const rows = [
    { ...base, class_id: "plan-o", class_label_raw: "O", class_code: null, seats: 64, groups_count: 2 },
    { ...base, class_id: "plan-d", class_label_raw: "D - angielski", class_code: null, seats: 32, groups_count: 1 },
    { ...base, class_id: "pts-1a", class_label_raw: "1A - (O) - mat, fiz, ang", class_code: "1A", min_points: 170 },
    { ...base, class_id: "pts-1b", class_label_raw: "1B - (O) - pol, his, ang", class_code: "1B", min_points: 150 },
  ];
  const [school] = buildSchools([{ school_id: "s", name: "LO", city: "Warszawa", district: "Wola", street: "Prosta", number: "5" }], rows);
  assert.deepEqual(ids(school.classes), ["pts-1a", "pts-1b"]);
  assert.deepEqual(school.plan, { seats: 96, groups: 3 });
  assert.equal(school.address, "Prosta 5, Warszawa");
  const [planOnly] = buildSchools([], rows.slice(0, 2));
  assert.deepEqual(ids(planOnly.classes), ["plan-d", "plan-o"]);
  assert.equal(planOnly.plan, null);
});

test("approximate school locations are labelled; commute details describe how demanding it is", () => {
  const [school] = buildSchools([{ school_id: "s", name: "LO", lat: 52.2, lon: 21, geocode_precision: "street" }],
    [{ school_id: "s", class_id: "c", school_year: "2026/2027" }]);
  assert.equal(isApproximate(school), true);
  assert.equal(travelText(school, { minutes: 35, transfers: 0, walkMinutes: 8, waitMinutes: 2 }),
    "35 min (bez przesiadek, 8 min pieszo, 2 min czekania, łatwy; lokalizacja przybliżona)");
  assert.equal(travelBurden({ minutes: 50, transfers: 1, walkMinutes: 10, waitMinutes: 5 }), "średni");
  assert.equal(travelBurden({ minutes: 70, transfers: 2, walkMinutes: 10, waitMinutes: 5 }), "uciążliwy");
  assert.equal(travelBurden({ minutes: 40 }), null);
  assert.equal(travelBurden({ minutes: 30, transfers: 0, walkMinutes: null, waitMinutes: null }), null);
  assert.equal(travelText(school, { minutes: 40 }), "40 min (lokalizacja przybliżona)");
});

test("sorts by threshold or travel time, unknown values last", () => {
  const list = schools();
  assert.equal(sortSchools(list, "threshold-desc")[0].id, "wola-liceum-testowe-1");
  assert.equal(sortSchools(list, "threshold-asc")[0].id, "unknown-school-9");
  assert.deepEqual(thresholdRange(list.find((school) => school.id === "wola-liceum-testowe-1")!.classes), { lo: 150.5, hi: 150.5 });
  const travel = new Map([["mokotow-technikum-testowe-2", { minutes: 20 }], ["wola-liceum-testowe-1", { minutes: 50 }]]);
  assert.deepEqual(sortSchools(list, "travel", travel).slice(0, 2).map((school) => school.id), ["mokotow-technikum-testowe-2", "wola-liceum-testowe-1"]);
});

test("archival threshold sorting falls back only when the full current offer has no minimum", () => {
  const [piaseczno] = buildSchools([{ school_id: "piaseczno", city: "Piaseczno" }], [{
    school_id: "piaseczno", class_id: "archive", school_year: "2024/2025", id_status: "confirmed",
    min_points: 120, points_year: 2024, points_kind: "zakwalifikowani", points_scale: null,
    source: "piaseczno-thresholds-county", source_kind: "official_public",
  }]);
  const [warsaw] = buildSchools([{ school_id: "warsaw", city: "Warszawa" }], [{
    school_id: "warsaw", class_id: "current", school_year: "2026/2027", id_status: "confirmed",
    min_points: 150, points_year: 2026, points_kind: "zakwalifikowani", points_scale: 200,
  }]);
  const noData = { ...piaseczno, id: "no-data", classes: [], historicalClasses: [] };
  assert.deepEqual(sortSchools([piaseczno, warsaw, noData], "threshold-desc").map((school) => school.id),
    ["warsaw", "piaseczno", "no-data"]);
  assert.deepEqual(sortSchools([piaseczno, warsaw, noData], "threshold-asc").map((school) => school.id),
    ["piaseczno", "warsaw", "no-data"]);

  const [piasecznoWithCurrent] = buildSchools([{ school_id: "piaseczno", city: "Piaseczno" }], [
    { school_id: "piaseczno", class_id: "current", school_year: "2026/2027", id_status: "confirmed",
      min_points: 125, points_year: 2026, points_kind: "zakwalifikowani", points_scale: 200 },
    { school_id: "piaseczno", class_id: "archive", school_year: "2024/2025", id_status: "confirmed",
      min_points: 120, points_year: 2024, points_kind: "zakwalifikowani", points_scale: null,
      source: "piaseczno-thresholds-county", source_kind: "official_public" },
  ]);
  const filteredCurrent = { ...piasecznoWithCurrent, classes: [{ ...piasecznoWithCurrent.classes[0], threshold: {
    ...piasecznoWithCurrent.classes[0].threshold, min: null,
  } }] };
  assert.deepEqual(sortSchools([filteredCurrent, warsaw], "threshold-asc", new Map(), [piasecznoWithCurrent, warsaw])
    .map((school) => school.id), ["warsaw", "piaseczno"]);
});

test("thresholds are labelled by kind and missing ones never show as zero", () => {
  const all = schools().flatMap((school) => school.classes);
  const get = (id: string) => thresholdText(all.find((item) => item.id === id)!.threshold);
  assert.equal(get("c-1a-2026"), "Próg zakwalifikowanych 2026: min 150,5, mediana 171,25, max 190 (skala 200 pkt).");
  const missing = "Oficjalnych progów nie ma - nie znaleziono źródła oficjalnych progów. Znasz je? Zgłoś w issue";
  assert.equal(get("c-1b-2026"), missing);
  assert.equal(get("c-tech-2026"), missing);
  assert.equal(REPORT_URL, "https://github.com/okulewicz/mazowian-highschool-search/issues/121");
  const none = { min: null, max: null, median: null, note: null, kind: null, year: null, scale: null };
  assert.equal(isMissingThreshold(none), true);
  assert.equal(isMissingThreshold({ ...none, note: "max: Laureat" }), false);
  assert.equal(isMissingThreshold({ ...none, min: 100 }), false);
  assert.match(get("c-1c-2026"), /^Próg zakwalifikowanych 2026: brak liczbowego progu\. Uwaga ze źródła: Laureat\./);
  const przyjeci = { min: 100, max: null, median: null, note: null, kind: "przyjeci" as const, year: "2025", scale: null };
  assert.equal(thresholdText(przyjeci), "Próg przyjętych 2025: min 100.");
});

test("filters by type, profile, language, bilingual, threshold and travel", () => {
  const list = schools();
  const run = (patch: Partial<typeof NO_FILTERS>, travel = new Map()) => ids(filterSchools(list, { ...NO_FILTERS, ...patch }, travel));
  assert.equal(run({}).length, 4);
  assert.deepEqual(run({ schoolType: "technikum" }), ["mokotow-technikum-testowe-2"]);
  assert.deepEqual(run({ schoolType: "branzowa" }), ["ursynow-branzowa-testowa-3"]);
  assert.deepEqual(run({ profile: "PROGRAMISTA" }), ["mokotow-technikum-testowe-2"]);
  assert.deepEqual(run({ profile: "chem" }), ["wola-liceum-testowe-1"]);
  assert.deepEqual(run({ language: "hiszp" }), ["wola-liceum-testowe-1"]);
  assert.deepEqual(run({ bilingualOnly: true }), ["wola-liceum-testowe-1"]);
  assert.deepEqual(run({ district: "Mokotów" }), ["mokotow-technikum-testowe-2"]);
  assert.deepEqual(run({ name: "wymyslona" }), ["ursynow-branzowa-testowa-3"]);
  const wola = filterSchools(list, { ...NO_FILTERS, myPoints: 140 }).find((school) => school.id === "wola-liceum-testowe-1")!;
  assert.deepEqual(ids(wola.classes), ["c-1b-2026", "c-1c-2026"]);
  assert.deepEqual(run({ myPoints: 140, hideNoThreshold: true }), ["unknown-school-9"]);
  const travel = new Map([["wola-liceum-testowe-1", { minutes: 50 }], ["unknown-school-9", { status: "noroute" as const }]]);
  assert.ok(!run({ maxTravel: 40 }, travel).includes("wola-liceum-testowe-1"));
  assert.ok(run({ maxTravel: 40 }, travel).includes("unknown-school-9"));
  assert.ok(run({ maxTravel: 60 }, travel).includes("wola-liceum-testowe-1"));
});

test("accepts only http(s) source links and computes travel minutes", () => {
  assert.equal(safeUrl("javascript:alert(1)"), null);
  assert.equal(safeUrl("not a url"), null);
  assert.equal(safeUrl("https://example.invalid/x"), "https://example.invalid/x");
  assert.equal(travelMinutes("2026-12-14T07:55:00+01:00", "2026-12-14T08:35:00+01:00"), 40);
  assert.equal(travelMinutes("x", "y"), null);
});

test("filters by directions, subjects, class type and technikum profession (issue #45)", () => {
  const list = schools();
  const run = (patch: Partial<typeof NO_FILTERS>) => ids(filterSchools(list, { ...NO_FILTERS, ...patch }).flatMap((school) => school.classes));
  assert.deepEqual(run({ tags: ["humanistyczny"] }), ["c-orphan-2026"]);
  assert.deepEqual(run({ tags: ["informatyczny"] }), ["c-tech-2026"]);
  assert.deepEqual(run({ tags: ["uslugowy"] }), ["c-bs-2026"]);
  assert.ok(run({ tags: ["sportowy"] }).includes("c-1c-2026"));
  assert.ok(!run({ tags: ["sportowy"] }).includes("c-1a-2026"));
  assert.ok(run({ tags: ["ekonomiczny", "sportowy"] }).includes("c-1a-2026"));
  assert.ok(!run({ tags: ["ekonomiczny", "sportowy"], matchAll: true }).includes("c-1a-2026"));
  assert.ok(run({ tags: ["politechniczny", "sportowy"], matchAll: true }).includes("c-1c-2026"));
  assert.deepEqual(run({ tags: ["inny"] }), ["c-orphan-1b-2026"]);
  assert.deepEqual(run({ subjects: ["mat", "fiz"], matchAll: true }).filter((id) => id !== "c-bs-2026" && id !== "c-tech-2026"), ["c-1c-2026"]);
  assert.ok(run({ subjects: ["mat", "fiz"] }).includes("c-1a-2026"));
  assert.ok(run({ subjects: ["his"] }).includes("c-orphan-2026"));
  assert.deepEqual(run({ classType: "sportowy" }).filter((id) => id !== "c-bs-2026"), ["c-1c-2026"]);
  assert.deepEqual(run({ profession: "programista" }), ["c-tech-2026"]);
  assert.deepEqual(run({ profession: "KUCHARZ" }), ["c-bs-2026"]);
});

test("unknown subjects and class types never exclude a class (null is not a mismatch)", () => {
  const [bare] = buildSchools([], [{ school_id: "x", class_id: "unknown-profile", school_year: "2026/2027", class_label_raw: "O" }], tagConfig);
  const all = filterSchools([bare, ...schools()], { ...NO_FILTERS, tags: ["artystyczny"], subjects: ["hmuz"], matchAll: true })
    .flatMap((school) => school.classes);
  assert.deepEqual(ids(all), ["unknown-profile"]);
  const typed = filterSchools(schools(), { ...NO_FILTERS, classType: "dwujezyczny" }).flatMap((school) => school.classes);
  assert.ok(typed.some((item) => item.classType === null));
});
