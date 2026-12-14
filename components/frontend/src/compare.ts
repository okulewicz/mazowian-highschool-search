// Side-by-side comparison of selected classes (issue #38). Pure model; the DOM is in classes-view.ts.
import { thresholdText, travelText, type ClassView, type SchoolView, type Travel } from "./school-classes.ts";
import { recordSourceText } from "./provenance.ts";

export const MAX_COMPARED = 4;
export type CompareEntry = { school: SchoolView; item: ClassView; travel?: Travel };
export type CompareTable = { headers: string[]; rows: { label: string; cells: string[] }[]; warnings: string[] };

export const compareKey = (schoolId: string, classId: string): string => JSON.stringify([schoolId, classId]);

export function toggleCompare(keys: string[], key: string, max = MAX_COMPARED): string[] {
  if (keys.includes(key)) return keys.filter((item) => item !== key);
  return keys.length >= max ? keys : [...keys, key];
}

const unknown = "brak danych";
const decimal = (value: number | null) => (value === null ? unknown : String(value).replace(".", ","));

export function compareTable(entries: CompareEntry[]): CompareTable {
  const rows: [string, (entry: CompareEntry) => string][] = [
    ["Szkoła", ({ school }) => school.name],
    ["Dzielnica", ({ school }) => school.district ?? unknown],
    ["Oddział", ({ item }) => item.label],
    ["Typ oddziału", ({ item }) => item.classType ?? unknown],
    ["Profil / zawód", ({ item }) => item.profile ?? unknown],
    ["Kategorie profilu", ({ item }) => (item.subjects === null && !item.tags.length ? unknown : item.tags.join(", ") || "brak kategorii")],
    ["Język", ({ item }) => item.languages ?? unknown],
    ["Klasa dwujęzyczna", ({ item }) => (item.bilingual ? `tak${item.bilingualLanguage ? ` (${item.bilingualLanguage})` : ""}` : "nie")],
    ["Grupy", ({ item }) => decimal(item.groups)],
    ["Miejsca", ({ item }) => decimal(item.seats)],
    ["Próg", ({ item }) => thresholdText(item.threshold)],
    ["Dojazd", ({ school, travel }) => travelText(school, travel)],
    ["Nabór", ({ item }) => item.schoolYear ?? unknown],
    ["Źródło danych", ({ item }) => recordSourceText(item)],
  ];
  // Entries that carry any threshold information, also a kind without a usable number.
  const numeric = entries.filter(({ item: { threshold } }) =>
    threshold.min !== null || threshold.median !== null || threshold.max !== null || threshold.kind !== null);
  const kinds = new Set(numeric.map(({ item }) => item.threshold.kind ?? "nieznany"));
  const years = new Set(numeric.map(({ item }) => item.threshold.year ?? "nieznany"));
  const warnings = [
    kinds.size > 1 ? "Progi zakwalifikowanych i przyjętych (lub o nieznanym rodzaju) to różne wielkości - nie porównuj ich wprost." : null,
    years.size > 1 ? "Progi pochodzą z różnych lat." : null,
    entries.some(({ school }) => school.provisional) ? "Część danych jest niezweryfikowana (identyfikator wstępny lub niejednoznaczny)." : null,
  ].filter((warning) => warning !== null);
  return {
    headers: entries.map(({ school, item }) => `${school.name}: ${item.label}`),
    rows: rows.map(([label, cell]) => ({ label, cells: entries.map(cell) })),
    warnings,
  };
}
