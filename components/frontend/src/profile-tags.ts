// Profile-tag model (issue #45): maps extended subjects to category tags using a
// configuration file (config/profile-tags.json), never code.
import { fold } from "./school-classes.ts";

export const UNKNOWN_SUBJECT_TAG = "inne";
export type SubjectInfo = { name: string; tags: string[] };
export type TagConfig = { tags: string[]; subjects: Record<string, SubjectInfo>; classTypes: Record<string, string[]> };
export const EMPTY_TAG_CONFIG: TagConfig = { tags: [UNKNOWN_SUBJECT_TAG], subjects: {}, classTypes: {} };

export const subjectCode = (text: string): string => fold(text).replace(/[^a-z0-9]/g, "");

function tagList(value: unknown, known: string[], where: string): string[] {
  if (!Array.isArray(value) || value.some((tag) => typeof tag !== "string" || !known.includes(tag))) {
    throw new Error(`profile-tags: nieznany tag w ${where}.`);
  }
  return value as string[];
}

export function parseTagConfig(value: unknown): TagConfig {
  const file = value as Record<string, unknown> | null;
  if (!file || typeof file !== "object" || file.version !== 1) throw new Error("profile-tags: nieobsługiwana wersja.");
  if (!Array.isArray(file.tags) || file.tags.some((tag) => typeof tag !== "string")) throw new Error("profile-tags: brak listy tagów.");
  const tags = file.tags as string[];
  const subjects: Record<string, SubjectInfo> = {};
  for (const [code, entry] of Object.entries((file.subjects ?? {}) as Record<string, { name?: unknown; tags?: unknown }>)) {
    subjects[subjectCode(code)] = {
      name: typeof entry?.name === "string" ? entry.name : code,
      tags: tagList(entry?.tags, tags, `przedmiocie ${code}`),
    };
  }
  const classTypes: Record<string, string[]> = {};
  for (const [type, list] of Object.entries((file.class_types ?? {}) as Record<string, unknown>)) {
    classTypes[fold(type)] = tagList(list, tags, `typie oddziału ${type}`);
  }
  return { tags, subjects, classTypes };
}

// Tags of one class, in the order of the configured tag list. `subjects` null means unknown.
export function classTags(config: TagConfig, subjects: string[] | null, classType: string | null): string[] {
  const found = new Set<string>(classType ? config.classTypes[fold(classType)] ?? [] : []);
  for (const subject of subjects ?? []) {
    const info = config.subjects[subjectCode(subject)];
    for (const tag of info ? info.tags : [UNKNOWN_SUBJECT_TAG]) found.add(tag);
  }
  const order = [...config.tags, ...found].filter((tag, index, all) => all.indexOf(tag) === index);
  return order.filter((tag) => found.has(tag));
}

function combine(selected: string[], has: (item: string) => boolean, all: boolean): boolean {
  return all ? selected.every(has) : selected.some(has);
}

// Unknown (null) subjects never exclude a class.
export function matchesTags(selected: string[], tags: string[], known: boolean, all: boolean): boolean {
  return !selected.length || !known || combine(selected, (tag) => tags.includes(tag), all);
}

export function matchesSubjects(selected: string[], subjects: string[] | null, all: boolean): boolean {
  if (!selected.length || subjects === null) return true;
  const codes = subjects.map(subjectCode);
  return combine(selected.map(subjectCode), (code) => codes.includes(code), all);
}
