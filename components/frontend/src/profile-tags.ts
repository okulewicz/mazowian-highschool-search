// Profile classification (issue #45, proposal v2): "kierunki" derived by rules from the
// combination of extended subjects, the class type and the technikum profession.
// The rules live in config/profile-tags.json (configuration, not code).
import { fold } from "./school-classes.ts";

export const OTHER_DIRECTION = "inny";
type Rule = { all: string[]; any: string[]; minAny: number; none: string[] };
export type Direction = {
  id: string; label: string; hint: string; fallback: boolean;
  rules: Rule[]; classTypes: string[]; professions: string[];
};
export type TagConfig = {
  // Direction ids in display order, ending with OTHER_DIRECTION.
  tags: string[]; labels: Record<string, string>; hints: Record<string, string>;
  subjects: Record<string, { name: string }>; aliases: Record<string, string>; directions: Direction[];
  // Exact profession name (folded) -> directions; keywords of the directions are the fallback.
  professions: Record<string, string[]>;
  // Folded label keyword -> direction; a supplement to the subject rules (issue #166).
  labelKeywords: Record<string, string>;
  languages: Record<string, string>; markers: Record<string, string>;
};
export const EMPTY_TAG_CONFIG: TagConfig = {
  tags: [OTHER_DIRECTION], labels: { [OTHER_DIRECTION]: OTHER_DIRECTION }, hints: {}, subjects: {}, aliases: {}, directions: [],
  professions: {}, labelKeywords: {}, languages: {}, markers: {},
};

export const subjectCode = (text: string): string => fold(text).replace(/[^a-z0-9]/g, "");

const fail = (where: string): never => { throw new Error(`profile-tags: nieprawidłowa konfiguracja (${where}).`); };
const list = (value: unknown, where: string): string[] => {
  if (value === undefined) return [];
  if (!Array.isArray(value) || value.some((item) => typeof item !== "string")) fail(where);
  return value as string[];
};

export function parseTagConfig(value: unknown): TagConfig {
  const file = value as Record<string, unknown> | null;
  if (!file || typeof file !== "object" || file.version !== 2) throw new Error("profile-tags: nieobsługiwana wersja.");
  const subjects: Record<string, { name: string }> = {};
  const aliases: Record<string, string> = {};
  for (const [key, entry] of Object.entries((file.subjects ?? {}) as Record<string, Record<string, unknown>>)) {
    const code = subjectCode(key);
    if (!code || typeof entry?.name !== "string") fail(`przedmiot ${key}`);
    subjects[code] = { name: entry.name as string };
    for (const alias of [key, entry.name as string, ...list(entry.aliases, `aliasy ${key}`)]) aliases[subjectCode(alias)] = code;
  }
  const known = (codes: string[], where: string) => codes.map((item) => subjects[subjectCode(item)] ? subjectCode(item) : fail(where));
  if (!Array.isArray(file.directions)) fail("kierunki");
  const directions = (file.directions as Record<string, unknown>[]).map((entry, index): Direction => {
    const id = typeof entry?.id === "string" && entry.id && entry.id !== OTHER_DIRECTION ? entry.id : fail(`kierunek ${index}`);
    const rules = (Array.isArray(entry.rules) ? entry.rules : entry.rules === undefined ? [] : fail(id)) as Record<string, unknown>[];
    return {
      id, label: typeof entry.label === "string" ? entry.label : id, hint: typeof entry.hint === "string" ? entry.hint : "",
      fallback: entry.fallback === true,
      rules: rules.map((rule) => ({
        all: known(list(rule.all, id), id), any: known(list(rule.any, id), id), none: known(list(rule.none, id), id),
        minAny: typeof rule.min_any === "number" && rule.min_any >= 1 ? rule.min_any : 1,
      })),
      classTypes: list(entry.class_types, id).map(fold), professions: list(entry.professions, id).map(fold),
    };
  });
  const ids = directions.map((direction) => direction.id);
  if (new Set(ids).size !== ids.length) fail("powtórzony kierunek");
  const professions: Record<string, string[]> = {};
  for (const [name, value] of Object.entries((file.professions_map ?? {}) as Record<string, unknown>)) {
    professions[fold(name)] = list(value, `zawód ${name}`).map((id) => ids.includes(id) ? id : fail(`zawód ${name}`));
  }
  const labelKeywords: Record<string, string> = {};
  for (const [keyword, target] of Object.entries((file.label_keywords ?? {}) as Record<string, unknown>)) {
    const id = typeof target === "string" && ids.includes(target) && fold(keyword) ? target : fail(`słowo kluczowe ${keyword}`);
    labelKeywords[fold(keyword)] = id;
  }
  const texts = (value: unknown, where: string) => Object.fromEntries(Object.entries((value ?? {}) as Record<string, unknown>)
    .map(([key, text]) => [key, typeof text === "string" ? text : fail(where)]));
  return {
    tags: [...ids, OTHER_DIRECTION],
    labels: Object.fromEntries([...directions.map((d) => [d.id, d.label]), [OTHER_DIRECTION, "inny / ogólny"]]),
    hints: Object.fromEntries(directions.map((d) => [d.id, d.hint])),
    subjects, aliases, directions, professions, labelKeywords,
    languages: Object.fromEntries(Object.entries(texts(file.languages, "języki")).map(([key, name]) => [fold(key), name])),
    markers: texts(file.language_markers, "oznaczenia języków"),
  };
}

// "ang (K) - niem (P)" -> "angielski (kontynuacja), niemiecki (od podstaw)"; unknown tokens stay as they are.
export function languageText(config: TagConfig, raw: string | null): string | null {
  if (!raw) return null;
  return raw.split(/\s+-\s+|,\s*/).map((token) => {
    const clean = token.trim().replace(/^jęz(?:yk\b|\.)\s*/i, "");
    const match = /^(\S+?)\.?\s*(\([A-Z]\)|\*[A-Z])?$/.exec(clean);
    if (!match) return clean;
    const name = config.languages[fold(match[1])];
    const marker = match[2] ? config.markers[match[2]] : undefined;
    if (!name) return clean;
    return marker ? `${name} (${marker})` : match[2] ? clean : name;
  }).filter((part) => part).join(", ") || null;
}

// Directions of a profession text; a class may list several professions ("Fryzjer, Sprzedawca").
function professionTags(config: TagConfig, profession: string): string[] {
  const exact = config.professions[fold(profession)];
  if (exact) return exact;
  const parts = profession.split(/,\s*/).map((part) => fold(part)).filter((part) => part);
  const found = new Set<string>();
  for (const part of parts) {
    const known = config.professions[part];
    if (known) for (const id of known) found.add(id);
    else for (const d of config.directions) if (d.professions.some((keyword) => part.includes(keyword))) found.add(d.id);
  }
  return [...found];
}

// Canonical subject codes; an unknown abbreviation keeps its own folded code.
export function canonicalSubjects(config: TagConfig, subjects: string[] | null): string[] | null {
  if (subjects === null) return null;
  return [...new Set(subjects.map((subject) => config.aliases[subjectCode(subject)] ?? subjectCode(subject)).filter((code) => code))];
}

export const subjectName = (config: TagConfig, code: string): string => config.subjects[code]?.name ?? code;

function ruleMatches(rule: Rule, codes: string[]): boolean {
  if (!rule.all.length && !rule.any.length) return false;
  const has = (code: string) => codes.includes(code);
  return rule.all.every(has) && !rule.none.some(has) &&
    (!rule.any.length || rule.any.filter(has).length >= rule.minAny);
}

// Directions of one class, in configured order. Unknown inputs (no subjects, type,
// profession or label keyword) give no direction; known inputs that match nothing give OTHER_DIRECTION.
export function classTags(
  config: TagConfig, subjects: string[] | null, classType: string | null, profession: string | null = null, label: string | null = null,
): string[] {
  const codes = canonicalSubjects(config, subjects);
  const job = profession ? fold(profession) : "";
  const type = classType ? fold(classType) : "";
  const bySubjects = (fallback: boolean) => codes === null ? [] : config.directions
    .filter((d) => d.fallback === fallback && d.rules.some((rule) => ruleMatches(rule, codes))).map((d) => d.id);
  const found = new Set(bySubjects(false));
  if (!found.size) for (const id of bySubjects(true)) found.add(id);
  for (const d of config.directions) {
    if (type && d.classTypes.includes(type)) found.add(d.id);
  }
  const text = label ? fold(label) : "";
  for (const [keyword, id] of Object.entries(config.labelKeywords)) if (text.includes(keyword)) found.add(id);
  if (profession) for (const id of professionTags(config, profession)) found.add(id);
  const ordered = config.tags.filter((id) => found.has(id));
  if (!ordered.length && ((codes !== null && codes.length > 0) || job)) return [OTHER_DIRECTION];
  return ordered;
}

function combine(selected: string[], has: (item: string) => boolean, all: boolean): boolean {
  return all ? selected.every(has) : selected.some(has);
}

// A class with unknown classification (`known` false) is never excluded.
export function matchesTags(selected: string[], tags: string[], known: boolean, all: boolean): boolean {
  return !selected.length || !known || combine(selected, (tag) => tags.includes(tag), all);
}

// `codes` are canonical subject codes; null (unknown) never excludes.
export function matchesSubjects(selected: string[], codes: string[] | null, all: boolean): boolean {
  if (!selected.length || codes === null) return true;
  return combine(selected, (code) => codes.includes(code), all);
}