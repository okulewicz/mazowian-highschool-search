// Pure model of the school classes view: validates the published artifacts
// (components/school-data-format), joins them by school_id and filters them.
import { EMPTY_TAG_CONFIG, classTags, matchesSubjects, matchesTags, type TagConfig } from "./profile-tags.ts";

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
  subjects: string[] | null; tags: string[];
  groups: number | null; seats: number | null; threshold: Threshold;
  sourceUrl: string | null; retrievedAt: string | null; source: string | null; sourceKind: string | null;
};
export type SchoolView = {
  id: string; name: string; knownSchool: boolean; district: string | null; street: string | null;
  schoolType: SchoolType | null; lat: number | null; lon: number | null; provisional: boolean;
  classes: ClassView[];
};
export type Travel = { minutes: number } | { status: "noroute" | "error" | "nocoords" };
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

function classView(record: Record<string, unknown>, type: SchoolType | null, index: number, config: TagConfig): ClassView {
  const subjects = strings(record.extended_subjects);
  const known = Array.isArray(record.extended_subjects) ? subjects : null;
  const bilingualLanguage = str(record.bilingual_language);
  const bilingual = str(record.class_type)?.startsWith("dwuj") === true || bilingualLanguage !== null;
  const vocational = type === "technikum" || type === "branzowa";
  const profile = vocational
    ? str(record.profession) ?? str(record.profession_raw)
    : str(record.profile_name) ?? (subjects.length ? subjects.join(", ") : null);
  const languages = str(record.language_track_raw) ?? (strings(record.languages).join(", ") || null) ?? bilingualLanguage;
  return {
    id: str(record.class_id) ?? `${record.school_id}#${index}`,
    label: str(record.class_label_raw) ?? str(record.class_code) ?? "oddział bez nazwy",
    code: str(record.class_code), schoolYear: str(record.school_year), classType: str(record.class_type),
    profile, languages, bilingual, bilingualLanguage,
    profession: vocational ? str(record.profession) ?? str(record.profession_raw) : null,
    subjects: known, tags: classTags(config, known, str(record.class_type)),
    groups: positive(record.groups_count), seats: positive(record.seats), threshold: threshold(record),
    sourceUrl: safeUrl(record.source_url), retrievedAt: str(record.retrieved_at),
    source: str(record.source), sourceKind: str(record.source_kind),
  };
}

// One school per school_id; only its newest school year is listed.
// A Warsaw school has a district; outside Warsaw the city stands in for it (filter and place line).
const districtOf = (school: Record<string, unknown> | undefined): string | null =>
  str(school?.district) ?? (str(school?.city) !== "Warszawa" ? str(school?.city) : null);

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
    const newest = rows.map((row) => str(row.school_year) ?? "").sort().at(-1) ?? "";
    const current = rows.filter((row) => (str(row.school_year) ?? "") === newest);
    const flags = strings(school?.flags);
    const lat = typeof school?.lat === "number" && Math.abs(school.lat) <= 90 ? school.lat : null;
    const lon = typeof school?.lon === "number" && Math.abs(school.lon) <= 180 ? school.lon : null;
    return {
      id, name: str(school?.name) ?? id, knownSchool: !!school, district: districtOf(school), street: str(school?.street),
      schoolType: type, lat: lat !== null && lon !== null ? lat : null, lon: lat !== null && lon !== null ? lon : null,
      provisional: flags.includes("ambiguous_key") || current.some((row) => row.id_status !== "confirmed"),
      classes: current.map((row, index) => classView(row, type, index, config)),
    };
  }).sort((a, b) => a.name.localeCompare(b.name, "pl"));
}

const pl = (value: number) => String(value).replace(".", ",");

// True when there is nothing to show but the "no official threshold" notice (a published 0 counts as missing).
export const isMissingThreshold = (value: Threshold): boolean =>
  value.min === null && value.median === null && value.max === null && !value.note;

export function thresholdText(value: Threshold): string {
  const parts = [
    value.min !== null ? `min ${pl(value.min)}` : null,
    value.median !== null ? `mediana ${pl(value.median)}` : null,
    value.max !== null ? `max ${pl(value.max)}` : null,
  ].filter((part) => part !== null);
  if (!parts.length && !value.note) return `${NO_THRESHOLD_TEXT} ${REPORT_PROMPT} ${REPORT_LINK_TEXT}`;
  const kind = value.kind === "zakwalifikowani" ? "zakwalifikowanych"
    : value.kind === "przyjeci" ? "przyjętych" : "(rodzaj progu nieznany)";
  const year = value.year ? ` ${value.year}` : "";
  const scale = value.scale !== null && parts.length ? ` (skala ${pl(value.scale)} pkt)` : "";
  const note = value.note ? ` Uwaga ze źródła: ${value.note}.` : "";
  return `Próg ${kind}${year}: ${parts.length ? parts.join(", ") : "brak liczbowego progu"}${scale}.${note}`;
}

export function travelText(school: SchoolView, travel?: Travel): string {
  if (!travel) return school.lat === null ? "Dojazd: brak współrzędnych szkoły." : "Dojazd: nie obliczono.";
  if ("minutes" in travel) return `Dojazd (szacunek OTP): ${travel.minutes} min.`;
  return travel.status === "nocoords" ? "Dojazd: brak współrzędnych szkoły."
    : travel.status === "noroute" ? "Dojazd: nie znaleziono trasy." : "Dojazd: błąd usługi tras.";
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
  if (!matchesTags(filters.tags, item.tags, item.subjects !== null, filters.matchAll)) return false;
  if (!matchesSubjects(filters.subjects, item.subjects, filters.matchAll)) return false;
  if (item.threshold.min === null) return !filters.hideNoThreshold;
  return filters.myPoints === null || item.threshold.min <= filters.myPoints;
}

// Unknown thresholds and unknown travel times never exclude a school by themselves.
export function filterSchools(schools: SchoolView[], filters: Filters, travel: Map<string, Travel> = new Map()): SchoolView[] {
  const name = fold(filters.name);
  return schools.flatMap((school) => {
    if (name && !fold(`${school.name} ${school.street ?? ""}`).includes(name)) return [];
    if (filters.district && school.district !== filters.district) return [];
    if (filters.schoolType && school.schoolType !== filters.schoolType) return [];
    const time = travel.get(school.id);
    if (filters.maxTravel !== null && time && "minutes" in time && time.minutes > filters.maxTravel) return [];
    const classes = school.classes.filter((item) => matchesClass(item, filters, school.schoolType));
    return classes.length ? [{ ...school, classes }] : [];
  });
}
