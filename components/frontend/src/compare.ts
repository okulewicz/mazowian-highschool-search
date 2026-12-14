// Side-by-side comparison of selected classes (issue #38). Pure model; the DOM is in classes-view.ts.
import { thresholdText, travelText, type ClassView, type SchoolView, type Travel } from "./school-classes.ts";
import { recordSourceText } from "./provenance.ts";

export const MAX_COMPARED = 6;
export type CompareEntry = { school: SchoolView; item: ClassView; travel?: Travel };
export type CompareOptions = {
  // Direction id -> label, the school profile text per school id, and the user's own points.
  labels?: Record<string, string>; profiles?: Map<string, string>; myPoints?: number | null;
};
export type CompareTable = { headers: string[]; rows: { label: string; cells: string[] }[]; warnings: string[] };

export const compareKey = (schoolId: string, classId: string): string => JSON.stringify([schoolId, classId]);

export function toggleCompare(keys: string[], key: string, max = MAX_COMPARED): string[] {
  if (keys.includes(key)) return keys.filter((item) => item !== key);
  return keys.length >= max ? keys : [...keys, key];
}

const unknown = "brak danych";
const decimal = (value: number | null) => (value === null ? unknown : String(value).replace(".", ","));

// Margin of the user's points over last round's minimum; context, not a prediction.
export function pointsMargin(myPoints: number | null | undefined, item: ClassView): string | null {
  if (myPoints == null) return null;
  if (item.threshold.min === null) return "brak progu do porównania";
  const margin = Math.round((myPoints - item.threshold.min) * 10) / 10;
  const text = String(Math.abs(margin)).replace(".", ",");
  return margin >= 0 ? `${text} pkt powyżej zeszłorocznego minimum` : `${text} pkt poniżej zeszłorocznego minimum`;
}

export function compareTable(entries: CompareEntry[], options: CompareOptions = {}): CompareTable {
  const label = (id: string) => options.labels?.[id] ?? id;
  const rows: [string, (entry: CompareEntry) => string][] = [
    ["Szkoła", ({ school }) => school.name],
    ["Dzielnica", ({ school }) => school.district ?? unknown],
    ["Oddział", ({ item }) => item.label],
    ["Kierunek", ({ item }) => (item.tags.length ? item.tags.map(label).join(", ") : unknown)],
    ["Przedmioty rozszerzone / zawód", ({ item }) => item.profile ?? unknown],
    ["Typ oddziału", ({ item }) => item.classType ?? unknown],
    ["Język", ({ item }) => item.languages ?? unknown],
    ["Klasa dwujęzyczna", ({ item }) => (item.bilingual ? `tak${item.bilingualLanguage ? ` (${item.bilingualLanguage})` : ""}` : "nie")],
    ["Miejsca", ({ item }) => decimal(item.seats)],
    ["Próg", ({ item }) => thresholdText(item.threshold)],
    ...(options.myPoints != null ? [["Twoje punkty a próg", ({ item }: CompareEntry) => pointsMargin(options.myPoints, item)!] as [string, (entry: CompareEntry) => string]] : []),
    ["Profil szkoły", ({ school }) => options.profiles?.get(school.id) ?? "za mało progów, by ocenić"],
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
    rows: rows.map(([name, cell]) => ({ label: name, cells: entries.map(cell) })),
    warnings,
  };
}