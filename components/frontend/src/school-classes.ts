// Pure model of the school classes view: validates the published artifacts
// (components/school-data-format), joins them by school_id and filters them.
import { EMPTY_TAG_CONFIG, canonicalSubjects, classTags, languageText, matchesSubjects, matchesTags, subjectName, type TagConfig } from "./profile-tags.ts";

export const SCHEMA_VERSION = 1;
export const NO_THRESHOLD_TEXT = "Oficjalnych progów nie ma - nie znaleziono źródła oficjalnych progów.";
export const REPORT_PROMPT = "Znasz je?";
export const REPORT_LINK_TEXT = "Zgłoś w issue";
export const REPORT_URL = "https://github.com/okulewicz/mazowian-highschool-search/issues/121";

export type SchoolType = "liceum" | "technikum" | "branzowa";
export type PointsKind = "zakwalifikowani" | "przyjeci";
export type Envelope = { records: Record<string, unknown>[]; skipped: number; generatedAt: string | null; sources: string[] };

export type Threshold = {
  min: number | null; max: number | null; median: number | null; note: string | null;
  kind: PointsKind | null; year: string | null; scale: number | null;
};
export type ClassView = {
  id: string; label: string; code: string | null; schoolYear: string | null; classType: string | null;
  profile: string | null; profession: string | null; languages: string | null; bilingual: boolean; bilingualLanguage: string | null;
  // Raw extended subjects as published, their canonical codes and readable names (null = unknown).
  subjects: string[] | null; subjectCodes: string[] | null; subjectNames: string[] | null; tags: string[];
  groups: number | null; seats: number | null; threshold: Threshold;
  sourceUrl: string | null; retrievedAt: string | null; source: string | null; sourceKind: string | null;
};
export type SchoolView = {
  id: string; name: string; knownSchool: boolean; district: string | null; street: string | null;
  // addressFromOsm: the house number/postcode were filled from OpenStreetMap, not the official source.
  address: string | null; addressFromOsm: boolean; schoolType: SchoolType | null; lat: number | null; lon: number | null;
  locationKey: string | null;
  // geocode_precision of the coordinates ("poi", "source", or an approximate value such as "street").
  precision: string | null; provisional: boolean; website: string | null;
  // Aggregate admission-plan rows hidden because per-class rows exist for the same year.
  plan: { seats: number | null; groups: number | null } | null;
  classes: ClassView[];
  historicalClasses: ClassView[];
};
export type HistoricalThresholdFilter = {
  state: "none" | "match" | "no-match" | "unknown";
  year: string | null;
  kinds: string[];
  hasUncomparable: boolean;
  hasUnknownScale: boolean;
};
export type TravelStats = { transfers: number | null; walkMinutes: number | null; waitMinutes: number | null };
export type Travel = ({ minutes: number; onFootOnly?: boolean } & Partial<TravelStats>) | { status: "noroute" | "error" | "nocoords" };
export type Filters = {
  name: string; district: string; schoolType: "" | SchoolType; profile: string; language: string;
  bilingualOnly: boolean; myPoints: number | null; hideNoThreshold: boolean; maxTravel: number | null;
  // Issue #45: category tags and extended subjects (any/all), class type and technikum profession.
  tags: string[]; subjects: string[]; matchAll: boolean; classType: string; profession: string;
};
export const NO_FILTERS: Filters = {
  name: "", district: "", schoolType: "", profile: "", language: "", bilingualOnly: false,
  myPoints: null, hideNoThreshold: false, maxTravel: null,
  tags: [], subjects: [], matchAll: false, classType: "", profession: "",
};
export type SortKey = "name" | "threshold-desc" | "threshold-asc" | "travel";

const str = (value: unknown): string | null =>
  typeof value === "string" && value.trim() ? value.trim() : null;
// Unknown is null, never 0: a published 0 is treated as missing data.
const positive = (value: unknown): number | null =>
  typeof value === "number" && Number.isFinite(value) && value > 0 ? value : null;
const strings = (value: unknown): string[] =>
  Array.isArray(value) ? value.flatMap((item) => str(item) ?? []) : [];

export function fold(text: string): string {
  return text.toLowerCase().replace(/ł/g, "l").normalize("NFD").replace(/[\u0300-\u036f]/g, "").replace(/\s+/g, " ").trim();
}

export function parseEnvelope(value: unknown, name: string): Envelope {
  if (!value || typeof value !== "object" || Array.isArray(value)) throw new Error(`${name}: nieprawidłowy plik.`);
  const file = value as Record<string, unknown>;
  if (file.schema_version !== SCHEMA_VERSION) throw new Error(`${name}: nieobsługiwana wersja schematu.`);
  if (!Array.isArray(file.records)) throw new Error(`${name}: brak listy rekordów.`);
  const records = file.records.filter((record): record is Record<string, unknown> =>
    !!record && typeof record === "object" && !Array.isArray(record) && str((record as Record<string, unknown>).school_id) !== null);
  return {
    records, skipped: file.records.length - records.length,
    generatedAt: str(file.generated_at), sources: strings(file.sources),
  };
}

export function schoolTypeOf(value: unknown): SchoolType | null {
  const text = typeof value === "string" ? fold(value) : "";
  if (text === "lo" || text.startsWith("liceum")) return "liceum";
  if (text.startsWith("technikum")) return "technikum";
  if (text.startsWith("branzowa")) return "branzowa";
  return null;
}

// Only http(s) links are rendered as links.
export function safeUrl(value: unknown): string | null {
  const text = str(value);
  if (!text) return null;
  try {
    const url = new URL(text);
    return url.protocol === "https:" || url.protocol === "http:" ? url.href : null;
  } catch {
    return null;
  }
}

function threshold(record: Record<string, unknown>): Threshold {
  const kind = record.points_kind === "zakwalifikowani" || record.points_kind === "przyjeci" ? record.points_kind : null;
  const year = record.points_year;
  return {
    min: positive(record.min_points), max: positive(record.max_points), median: positive(record.median_points),
    note: str(record.points_note), kind,
    year: typeof year === "number" || typeof year === "string" ? String(year) : null,
    scale: positive(record.points_scale),
  };
}

const shortName = (name: string) => name.replace(/^język /, "j. ").replace("wiedza o społeczeństwie", "WOS");

function classView(record: Record<string, unknown>, type: SchoolType | null, index: number, config: TagConfig): ClassView {
  const subjects = strings(record.extended_subjects);
  const known = Array.isArray(record.extended_subjects) ? subjects : null;
  const codes = canonicalSubjects(config, known);
  const names = codes === null ? null : codes.map((code) => shortName(subjectName(config, code)));
  const bilingualLanguage = languageText(config, str(record.bilingual_language));
  const bilingual = str(record.class_type)?.startsWith("dwuj") === true || str(record.bilingual_language) !== null;
  const vocational = type === "technikum" || type === "branzowa";
  const profile = vocational
    ? str(record.profession) ?? str(record.profession_raw)
    : str(record.profile_name) ?? (names?.length ? names.join(", ") : null);
  const rawTrack = str(record.language_track_raw);
  const languages = languageText(config, vocational ? rawTrack?.replace(/^Technik [^/]+\/\s*(?=jęz(?:yk\b|\.))/i, "") ?? null : rawTrack)
    ?? languageText(config, strings(record.languages).join(", ") || null) ?? bilingualLanguage;
  return {
    id: str(record.class_id) ?? `${record.school_id}#${index}`,
    label: str(record.class_label_raw) ?? str(record.class_code) ?? "oddział bez nazwy",
    code: str(record.class_code), schoolYear: str(record.school_year), classType: str(record.class_type),
    profile, languages, bilingual, bilingualLanguage,
    profession: vocational ? str(record.profession) ?? str(record.profession_raw) : null,
    subjects: known, subjectCodes: codes, subjectNames: names,
    tags: classTags(config, known, str(record.class_type), vocational ? str(record.profession) ?? str(record.profession_raw) : null, str(record.class_label_raw)),
    groups: positive(record.groups_count), seats: positive(record.seats), threshold: threshold(record),
    sourceUrl: safeUrl(record.source_url), retrievedAt: str(record.retrieved_at),
    source: str(record.source), sourceKind: str(record.source_kind),
  };
}

// A Warsaw school has a district; outside Warsaw the city stands in for it (filter and place line).
const districtOf = (school: Record<string, unknown> | undefined): string | null =>
  str(school?.district) ?? (str(school?.city) !== "Warszawa" ? str(school?.city) : null);

const isThresholdArchive = (record: Record<string, unknown>): boolean =>
  str(record.source)?.startsWith("piaseczno-thresholds-") === true;

export function buildSchools(
  schools: Record<string, unknown>[], classes: Record<string, unknown>[], config: TagConfig = EMPTY_TAG_CONFIG,
): SchoolView[] {
  const byId = new Map(schools.map((school) => [String(school.school_id), school]));
  const grouped = new Map<string, Record<string, unknown>[]>();
  for (const record of classes) {
    const id = String(record.school_id);
    grouped.set(id, [...(grouped.get(id) ?? []), record]);
  }
  return [...grouped].map(([id, rows]) => {
    const school = byId.get(id);
    const type = schoolTypeOf(school?.school_type);
    const offers = rows.filter((row) => !isThresholdArchive(row));
    const newest = offers.map((row) => str(row.school_year) ?? "").sort().at(-1) ?? "";
    const current = offers.filter((row) => (str(row.school_year) ?? "") === newest);
    // Per-class rows (with a class code, e.g. the Warsaw points table) describe the same classes as
    // the aggregate admission plan rows of that year; show the detailed ones and summarise the plan.
    const detailed = current.filter((row) => str(row.class_code) !== null);
    const aggregate = detailed.length ? current.filter((row) => str(row.class_code) === null) : [];
    const shown = detailed.length ? detailed : current;
    const history = rows.filter((row) => {
      const year = str(row.school_year);
      return year !== null && (isThresholdArchive(row) || year < newest) && row.source_kind === "official_public"
        && row.id_status === "confirmed" && !isMissingThreshold(threshold(row));
    }).sort((a, b) => String(b.school_year).localeCompare(String(a.school_year)));
    const sum = (key: string) => aggregate.some((row) => positive(row[key]) !== null)
      ? aggregate.reduce((total, row) => total + (positive(row[key]) ?? 0), 0) : null;
    const flags = strings(school?.flags);
    const lat = typeof school?.lat === "number" && Math.abs(school.lat) <= 90 ? school.lat : null;
    const lon = typeof school?.lon === "number" && Math.abs(school.lon) <= 180 ? school.lon : null;
    const street = str(school?.street);
    const city = str(school?.city);
    const number = str(school?.number);
    const address = street ? [street, number].filter((part) => part).join(" ") + (city ? `, ${city}` : "") : null;
    return {
      id, name: str(school?.name) ?? id, knownSchool: !!school, district: districtOf(school), street, address,
      addressFromOsm: address !== null && school?.address_source === "geocoder",
      locationKey: city && street && number ? JSON.stringify([city, street, number].map(fold)) : null,
      schoolType: type, lat: lat !== null && lon !== null ? lat : null, lon: lat !== null && lon !== null ? lon : null,
      precision: lat !== null && lon !== null ? str(school?.geocode_precision) : null,
      provisional: flags.includes("ambiguous_key") || shown.some((row) => row.id_status !== "confirmed"),
      website: safeUrl(school?.website_url),
      plan: aggregate.length ? { seats: sum("seats"), groups: sum("groups_count") } : null,
      classes: shown.map((row, index) => classView(row, type, index, config)),
      historicalClasses: history.map((row, index) => classView(row, type, shown.length + index, config)),
    };
  }).sort((a, b) => a.name.localeCompare(b.name, "pl"));
}

function historicalCycleYear(item: ClassView): number | null {
  for (const value of [item.schoolYear, item.threshold.year]) {
    const year = value?.match(/^\d{4}/)?.[0];
    if (year) return Number(year);
  }
  return null;
}

export function latestHistoricalThresholds(school: SchoolView): ClassView[] {
  const years = school.historicalClasses.flatMap((item) => historicalCycleYear(item) ?? []);
  if (!years.length) return [];
  const latest = Math.max(...years);
  return school.historicalClasses.filter((item) => historicalCycleYear(item) === latest);
}

export function comparableHistoricalThresholds(school: SchoolView): ClassView[] {
  return latestHistoricalThresholds(school).filter((item) =>
    item.threshold.min !== null && (item.threshold.scale === 200 || item.threshold.scale === null) && item.threshold.kind !== null);
}

export function historicalThresholdFilter(school: SchoolView, points: number): HistoricalThresholdFilter {
  const latest = latestHistoricalThresholds(school);
  if (!latest.length) return { state: "none", year: null, kinds: [], hasUncomparable: false, hasUnknownScale: false };
  const comparable = comparableHistoricalThresholds(school);
  const hasUncomparable = comparable.length !== latest.length;
  const hasUnknownScale = comparable.some((item) => item.threshold.scale === null);
  const kinds = [...new Set(latest.map((item) => item.threshold.kind === "zakwalifikowani" ? "zakwalifikowanych"
    : item.threshold.kind === "przyjeci" ? "przyjętych" : "rodzaj nieznany"))];
  const state = comparable.some((item) => item.threshold.min! <= points) ? "match"
    : hasUncomparable ? "unknown" : "no-match";
  const year = latest.map((item) => item.schoolYear ?? item.threshold.year).find((value) => value !== null) ?? null;
  return { state, year, kinds, hasUncomparable, hasUnknownScale };
}

const pl = (value: number) => String(value).replace(".", ",");

// True when there is nothing to show but the "no official threshold" notice (a published 0 counts as missing).
export const isMissingThreshold = (value: Threshold): boolean =>
  value.min === null && value.median === null && value.max === null && !value.note;

export function thresholdText(value: Threshold, year = value.year, showUnknownScale = false): string {
  const parts = [
    value.min !== null ? `min ${pl(value.min)}` : null,
    value.median !== null ? `mediana ${pl(value.median)}` : null,
    value.max !== null ? `max ${pl(value.max)}` : null,
  ].filter((part) => part !== null);
  if (!parts.length && !value.note) return `${NO_THRESHOLD_TEXT} ${REPORT_PROMPT} ${REPORT_LINK_TEXT}`;
  const kind = value.kind === "zakwalifikowani" ? "zakwalifikowanych"
    : value.kind === "przyjeci" ? "przyjętych" : "(rodzaj progu nieznany)";
  const yearText = year ? ` ${year}` : "";
  const scale = value.scale !== null && parts.length ? ` (skala ${pl(value.scale)} pkt)`
    : showUnknownScale && parts.length ? " (skala nieznana; ewentualny filtr orientacyjny bez przeliczania)" : "";
  const note = value.note ? ` Uwaga ze źródła: ${value.note}.` : "";
  return `Próg ${kind}${yearText}: ${parts.length ? parts.join(", ") : "brak liczbowego progu"}${scale}.${note}`;
}

// Approximate locations (e.g. the middle of the street) are labelled wherever coordinates are used.
export const APPROXIMATE_PRECISIONS = new Set(["street", "poi_street", "approximate"]);
export const isApproximate = (school: SchoolView) => school.precision !== null && APPROXIMATE_PRECISIONS.has(school.precision);
export function locationNote(school: SchoolView): string | null {
  if (school.precision === "poi_street") return "Przybliżona: budynek zespołu szkół na tej ulicy (OpenStreetMap).";
  if (isApproximate(school)) return "Przybliżona: środek ulicy - czas dojazdu jest szacunkiem.";
  return null;
}

const plural = (count: number, one: string, few: string, many: string) =>
  count === 1 ? one : count % 10 >= 2 && count % 10 <= 4 && (count % 100 < 12 || count % 100 > 14) ? few : many;

// How demanding the commute is: transfers and walking count, not only the total time. Unknown walking: no label.
export function travelBurden(travel: Travel | undefined): "łatwy" | "średni" | "uciążliwy" | null {
  if (!travel || !("minutes" in travel) || travel.transfers == null || travel.walkMinutes == null) return null;
  const walk = travel.walkMinutes;
  if (travel.transfers === 0 && walk <= 12 && travel.minutes <= 45) return "łatwy";
  if (travel.transfers <= 1 && walk <= 18 && travel.minutes <= 60) return "średni";
  return "uciążliwy";
}

export function travelDetails(travel: Travel | undefined): string {
  if (!travel || !("minutes" in travel)) return "";
  const parts = [
    travel.transfers === 0 ? "bez przesiadek"
      : travel.transfers != null ? `${travel.transfers} ${plural(travel.transfers, "przesiadka", "przesiadki", "przesiadek")}` : null,
    travel.walkMinutes != null ? `${travel.walkMinutes} min pieszo` : null,
    travel.waitMinutes != null && travel.waitMinutes > 0 ? `${travel.waitMinutes} min czekania` : null,
  ].filter((part) => part !== null);
  const burden = travelBurden(travel);
  return [...parts, burden].filter(Boolean).join(", ");
}

export function travelText(school: SchoolView, travel?: Travel): string {
  if (!travel) return school.lat === null || school.lon === null ? "brak lokalizacji" : "nie obliczono";
  if ("minutes" in travel) {
    const details = [travel.onFootOnly ? "tylko pieszo" : travelDetails(travel),
      isApproximate(school) ? "lokalizacja przybliżona" : ""].filter(Boolean).join("; ");
    return `${travel.minutes} min${details ? ` (${details})` : ""}`;
  }
  return travel.status === "nocoords" ? "brak lokalizacji"
    : travel.status === "noroute" ? "brak trasy" : "błąd wyznaczania trasy";
}

export function travelMinutes(start: string, end: string): number | null {
  const minutes = Math.round((Date.parse(end) - Date.parse(start)) / 60000);
  return Number.isFinite(minutes) && minutes >= 0 ? minutes : null;
}

// Profession is a technikum/branżowa notion: liceum classes are excluded, an unknown school type is not.
function matchesProfession(item: ClassView, type: SchoolType | null, profession: string): boolean {
  if (!profession) return true;
  if (type === "liceum") return false;
  return fold(`${item.profession ?? ""} ${item.label}`).includes(profession);
}

function matchesClass(item: ClassView, filters: Filters, type: SchoolType | null): boolean {
  const profile = fold(filters.profile), language = fold(filters.language);
  if (profile && !fold(`${item.profile ?? ""} ${item.label}`).includes(profile)) return false;
  if (language && !fold(`${item.languages ?? ""} ${item.label}`).includes(language)) return false;
  if (filters.bilingualOnly && !item.bilingual) return false;
  if (filters.classType && item.classType !== null && fold(item.classType) !== fold(filters.classType)) return false;
  if (!matchesProfession(item, type, fold(filters.profession))) return false;
  if (!matchesTags(filters.tags, item.tags, item.tags.length > 0, filters.matchAll)) return false;
  if (!matchesSubjects(filters.subjects, item.subjectCodes, filters.matchAll)) return false;
  if (item.threshold.min === null) return !filters.hideNoThreshold;
  return filters.myPoints === null || item.threshold.min <= filters.myPoints;
}

// Unknown thresholds and unknown travel times never exclude a school by themselves.
export function filterSchools(schools: SchoolView[], filters: Filters, travel: Map<string, Travel> = new Map()): SchoolView[] {
  const name = fold(filters.name);
  const otherClassFilters = fold(filters.profile) || fold(filters.language) || filters.bilingualOnly || filters.classType
    || fold(filters.profession) || filters.tags.length > 0 || filters.subjects.length > 0
    || filters.hideNoThreshold;
  const classFilters = otherClassFilters || filters.myPoints !== null;
  return schools.flatMap((school) => {
    if (name && !fold(`${school.name} ${school.street ?? ""}`).includes(name)) return [];
    if (filters.district && school.district !== filters.district) return [];
    if (filters.schoolType && school.schoolType !== filters.schoolType) return [];
    const time = travel.get(school.id);
    if (filters.maxTravel !== null && time && "minutes" in time && time.minutes > filters.maxTravel) return [];
    const hasCurrentThreshold = school.classes.some((item) => item.threshold.min !== null);
    const archiveFilter = filters.myPoints !== null && !hasCurrentThreshold
      ? historicalThresholdFilter(school, filters.myPoints) : null;
    if (archiveFilter?.state === "no-match") return [];
    if (!school.classes.length) {
      if (archiveFilter && archiveFilter.state !== "none" && !otherClassFilters) return [school];
      return school.historicalClasses.length && !classFilters ? [school] : [];
    }
    const classes = school.classes.filter((item) => matchesClass(item, filters, school.schoolType));
    return classes.length ? [{ ...school, classes }] : [];
  });
}

// Lowest and highest class minimum among the given classes (null when none has a threshold).
export function thresholdRange(classes: ClassView[]): { lo: number; hi: number } | null {
  const mins = classes.flatMap((item) => item.threshold.min ?? []);
  return mins.length ? { lo: Math.min(...mins), hi: Math.max(...mins) } : null;
}

// Orders compared classes by their own threshold range; unknown thresholds sort last.
// Descending: highest max first, ties by min. Ascending: lowest min first, ties by max.
export function compareClassThresholds(a: Threshold, b: Threshold, key: "threshold-desc" | "threshold-asc"): number {
  const sign = key === "threshold-desc" ? -1 : 1;
  const bound = (t: Threshold, primary: "min" | "max") => t[primary] ?? t[primary === "min" ? "max" : "min"];
  const [first, second] = key === "threshold-desc" ? (["max", "min"] as const) : (["min", "max"] as const);
  for (const field of [first, second]) {
    const x = bound(a, field), y = bound(b, field);
    if (x === null || y === null) return x === null ? (y === null ? 0 : 1) : -1;
    if (x !== y) return sign * (x - y);
  }
  return 0;
}

// Unknown values sort last in every order.
export function sortSchools(
  schools: SchoolView[], key: SortKey, travel: Map<string, Travel> = new Map(), allSchools: readonly SchoolView[] = schools,
): SchoolView[] {
  const allCurrent = new Map(allSchools.map((school) => [school.id, school]));
  const value = (school: SchoolView): number | null => {
    if (key === "travel") {
      const time = travel.get(school.id);
      return time && "minutes" in time ? time.minutes : null;
    }
    const range = thresholdRange(school.classes);
    if (range !== null) return key === "threshold-asc" ? range.lo : -range.hi;
    const original = allCurrent.get(school.id) ?? school;
    if (original.classes.some((item) => item.threshold.min !== null)) return null;
    const archiveRange = thresholdRange(comparableHistoricalThresholds(school));
    return archiveRange === null ? null : key === "threshold-asc" ? archiveRange.lo : -archiveRange.hi;
  };
  if (key === "name") return [...schools];
  return [...schools].sort((a, b) => {
    const x = value(a), y = value(b);
    if (x === null || y === null) return x === null ? (y === null ? 0 : 1) : -1;
    return x - y;
  });
}