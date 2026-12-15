import assert from "node:assert/strict";
import { test } from "node:test";
import {
  PROTOTYPE_NOTICE, dataLabel, feedSources, kindText, pointsKindText, recordSourceText, schoolSources, termsText,
} from "./provenance.ts";

const warsaw = {
  distribution: "local-only", demo: undefined,
  source_details: [
    { id: "warsaw-plan-2026-2027", title: "Plan naboru", publisher: "m.st. Warszawa", label: "planu naboru m.st. Warszawy 2026/27",
      kind: "official_public", source_url: "https://edukacja.um.warszawa.pl/plan-naboru", retrieved_at: "2026-12-14T10:00:00Z",
      edition: "2026/2027", points_kind: null, terms_status: "unconfirmed", distribution: "local-only" },
    { id: "bad", title: 5 },
    "x",
  ],
};

test("the prototype notice says what the project is and is not", () => {
  assert.match(PROTOTYPE_NOTICE, /prototyp/);
  assert.match(PROTOTYPE_NOTICE, /niekompletne lub nieaktualne/);
  assert.match(PROTOTYPE_NOTICE, /nie oficjalny serwis naboru/);
  assert.match(PROTOTYPE_NOTICE, /źródła w stopce/);
});

test("data label: demo, local Warsaw data, or nothing", () => {
  assert.equal(dataLabel({ demo: true, distribution: "local-only" }), "Dane demonstracyjne (syntetyczne): szkoły i progi są nieprawdziwe.");
  assert.equal(dataLabel(warsaw), "Dane lokalne, tylko do użytku lokalnego.");
  assert.equal(dataLabel({ distribution: "local-only" }), "Dane lokalne, tylko do użytku lokalnego.");
  assert.equal(dataLabel({ schema_version: 1 }), null);
  assert.equal(dataLabel(null), null);
});

test("school sources keep the published fields and skip malformed entries", () => {
  const rows = schoolSources(warsaw);
  assert.equal(rows.length, 2);
  assert.deepEqual(rows[0], {
    id: "warsaw-plan-2026-2027", title: "Plan naboru", publisher: "m.st. Warszawa", label: "planu naboru m.st. Warszawy 2026/27",
    kind: "official_public", url: "https://edukacja.um.warszawa.pl/plan-naboru", retrievedAt: "2026-12-14T10:00:00Z",
    edition: "2026/2027", pointsKind: null, terms: "unconfirmed", distribution: "local-only", processing: null,
  });
  assert.equal(rows[1].id, "bad");
  assert.equal(rows[1].title, null);
  assert.equal(rows[1].url, null);
  assert.deepEqual(schoolSources(null), []);
  assert.deepEqual(schoolSources({ source_details: "x" }), []);
});

test("unknown and legacy owner-only restrictions do not assert source restrictions", () => {
  const notice = "Local/LAN use only (owner decision of 14 Dec 2026). The reuse terms of the source files (Warsaw, powiat piaseczynski) are not confirmed, so do not redistribute or deploy this data publicly.";
  const legacy = { ...warsaw, notice, source_details: [warsaw.source_details[0]] };
  assert.equal(dataLabel(legacy), "Warunki ponownego użycia danych szkolnych są niepotwierdzone.");
  assert.equal(schoolSources(legacy)[0].distribution, null);
  const mixed = { ...legacy, source_details: [
    warsaw.source_details[0], { id: "another-source", distribution: "local-only" },
  ] };
  assert.equal(schoolSources(mixed)[1].distribution, "local-only");
  assert.equal(dataLabel(mixed), "Dane lokalne, tylko do użytku lokalnego.");
  assert.equal(dataLabel({ distribution: null }), "Warunki ponownego użycia danych szkolnych są niepotwierdzone.");
  assert.equal(schoolSources(warsaw)[0].distribution, "local-only");
});

test("only http(s) source links survive", () => {
  const rows = schoolSources({ source_details: [{ id: "a", source_url: "javascript:alert(1)" }, { id: "b", source_url: "https://example.org/x" }] });
  assert.deepEqual(rows.map((row) => row.url), [null, "https://example.org/x"]);
});

test("labels for terms, kind and points kind never hide unknowns", () => {
  assert.equal(termsText("unconfirmed"), "niepotwierdzone");
  assert.equal(termsText("confirmed"), "potwierdzone");
  assert.equal(termsText("synthetic"), "nie dotyczy (dane syntetyczne)");
  assert.equal(termsText(null), "brak danych");
  assert.equal(kindText("official_public"), "oficjalne dane publiczne");
  assert.equal(kindText("synthetic"), "dane syntetyczne");
  assert.equal(kindText("blog"), "inne (blog)");
  assert.equal(kindText(null), "brak danych");
  assert.equal(pointsKindText("zakwalifikowani"), "progi zakwalifikowanych");
  assert.equal(pointsKindText("przyjeci"), "progi przyjętych");
  assert.equal(pointsKindText(null), "Oficjalnych progów nie ma - nie znaleziono źródła oficjalnych progów.");
});

test("transport feeds expose licence, attribution, validity and the source", () => {
  const feeds = feedSources({ sources: [
    { id: "wkd", kind: "static-gtfs", license: "CC0-1.0", attribution: "Warszawska Kolej Dojazdowa", source_url: "https://mkuran.pl/gtfs/wkd.zip",
      retrieved_at: "2026-12-13T00:41:50Z", service_valid_from: "2025-12-14", service_valid_to: "2026-12-12" },
    { id: "geofabrik-mazowieckie", kind: "osm", license: "ODbL-1.0", attribution: "© OpenStreetMap contributors; Geofabrik GmbH" },
    null,
  ] });
  assert.equal(feeds.length, 2);
  assert.deepEqual(feeds[0], {
    id: "wkd", kind: "static-gtfs", license: "CC0-1.0", attribution: "Warszawska Kolej Dojazdowa", url: "https://mkuran.pl/gtfs/wkd.zip",
    retrievedAt: "2026-12-13T00:41:50Z", validFrom: "2025-12-14", validTo: "2026-12-12",
  });
  assert.equal(feeds[1].url, null);
  assert.deepEqual(feedSources({}), []);
});

test("per-record source text gives source, kind and retrieval date, or says the data is missing", () => {
  assert.equal(
    recordSourceText({ source: "warsaw-plan-2026-2027", sourceKind: "official_public", retrievedAt: "2026-12-14T10:00:00Z" }),
    "Źródło: warsaw-plan-2026-2027 (oficjalne dane publiczne), pobrano 2026-12-14T10:00:00Z.");
  assert.equal(recordSourceText({ source: null, sourceKind: null, retrievedAt: null }), "Źródło: brak danych, data pobrania: brak danych.");
});
