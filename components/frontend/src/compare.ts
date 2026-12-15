// Side-by-side comparison of selected classes (issue #38). Pure model; the DOM is in classes-view.ts.
import { isMissingThreshold, thresholdText, travelText, type ClassView, type SchoolView, type Travel } from "./school-classes.ts";
import { recordSourceText } from "./provenance.ts";

export type CompareEntry = { school: SchoolView; item: ClassView; travel?: { transit?: Travel; bike?: Travel } };
export type CompareOptions = {
  // Direction id -> label, the school profile text per school id, and the user's own points.
  labels?: Record<string, string>; profiles?: Map<string, string>; myPoints?: number | null;
};
// Threshold rows carry the value to colour per cell (null = not coloured); notes are footnotes shown below the table.
export type CompareRow = { label: string; cells: string[]; scores?: (number | null)[]; sourceUrls?: (string | null)[] };
export type CompareTable = {
  headers: string[]; rows: CompareRow[]; warnings: string[];
  notes: string[]; missingThreshold: boolean;
};

export const compareKey = (schoolId: string, classId: string): string => JSON.stringify([schoolId, classId]);

export function toggleCompare(keys: string[], key: string): string[] {
  if (keys.includes(key)) return keys.filter((item) => item !== key);
  return [...keys, key];
}

const unknown = "brak danych";
const decimal = (value: number | null) => (value === null ? unknown : String(value).replace(".", ","));

function comparisonLanguages(item: ClassView): string {
  const lines = item.languages?.split(", ") ?? [];
  // Warsaw data gives the whole track ("ang. - niem."); its first language leads the bilingual class.
  const main = item.bilingualLanguage?.split(", ")[0].replace(/ \([^)]*\)$/, "");
  if (item.bilingual && main) {
    const index = lines.findIndex((line) => line === main || line.startsWith(`${main} (`));
    if (index === -1) lines.push(`${main} (wiodący w klasie dwujęzycznej)`);
    else lines[index] = `${lines[index]} (wiodący w klasie dwujęzycznej)`;
  }
  return lines.join("\n") || unknown;
}

// Margin of the user's points over last round's minimum; context, not a prediction.
export function pointsMargin(myPoints: number | null | undefined, item: ClassView, historical = false): string | null {
  if (myPoints == null) return null;
  if (item.threshold.min === null || (historical && (item.threshold.scale !== 200 || item.threshold.kind === null))) {
    return "brak progu do porównania";
  }
  const margin = Math.round((myPoints - item.threshold.min) * 10) / 10;
  const text = String(Math.abs(margin)).replace(".", ",");
  return margin >= 0 ? `${text} pkt powyżej zeszłorocznego minimum` : `${text} pkt poniżej zeszłorocznego minimum`;
}

export const MISSING_SCORE = "—";
export const NOTE_MARK = "*";
const STATS = [["min", "min"], ["med", "median"], ["max", "max"]] as const;
type Stat = (typeof STATS)[number][1];

// Source notes such as "max: Laureat" belong to one statistic; other notes apply to the whole threshold.
function noteStats(note: string | null): Set<Stat> {
  const stats = new Set<Stat>();
  for (const part of note?.split(";").map((item) => item.trim()).filter(Boolean) ?? []) {
    const prefix = /^(min|med|mediana|median|max)\s*:/i.exec(part)?.[1].toLowerCase();
    if (prefix === "min" || prefix === "max") stats.add(prefix);
    else if (prefix) stats.add("median");
    else return new Set(STATS.map(([, stat]) => stat));
  }
  return stats;
}

const hasNumbers = (t: CompareEntry["item"]["threshold"]) => t.min !== null || t.median !== null || t.max !== null;
const isHistorical = ({ school, item }: CompareEntry) => school.historicalClasses.some((record) => record.id === item.id);
const thresholdYear = (entry: CompareEntry) => isHistorical(entry)
  ? entry.item.schoolYear ?? entry.item.threshold.year : entry.item.threshold.year;

// Black below 100 points; a soft green (100) - yellow (150) - red (200) background with dark text, clamped above 200.
export function scoreStyle(value: number): { color: string; background: string | null } {
  if (value < 100) return { color: "#000000", background: null };
  const t = Math.min(1, (value - 100) / 100);
  const hue = Math.round(t <= 0.5 ? 130 - 160 * t : 100 * (1 - t));
  return { color: `hsl(${hue} 65% 22%)`, background: `hsl(${hue} 75% 87%)` };
}

// Three numeric threshold rows for one year: values of another or an unknown year are never shown under it.
function thresholdRows(entries: CompareEntry[], headers: string[]) {
  const years = entries.flatMap((entry) => {
    const year = thresholdYear(entry);
    return hasNumbers(entry.item.threshold) && year ? [year] : [];
  });
  const year = years.sort().at(-1) ?? null;
  const notes: string[] = [];
  const marked = entries.map((entry, index) => {
    const { item } = entry;
    const { threshold } = item;
    const historical = isHistorical(entry);
    const itemYear = thresholdYear(entry);
    const column = `${NOTE_MARK} Kolumna ${index + 1} (${headers[index]}): `;
    if (year !== null && hasNumbers(threshold) && itemYear !== year) {
      const why = itemYear ? `próg z roku ${itemYear}` : "rok progu nieznany";
      notes.push(`${column}${why}, więc nie wpisano go w wiersze ${year}. ${thresholdText(threshold, itemYear, historical)}`);
      return { shown: false, stats: new Set<Stat>(STATS.map(([, stat]) => stat)) };
    }
    if (threshold.note) notes.push(`${column}uwaga ze źródła: ${threshold.note}.`);
    if (historical && hasNumbers(threshold) && threshold.scale !== 200) {
      notes.push(`${column}skala nieznana lub nieporównywalna; wartości pokazano bez przeliczenia.`);
    }
    return { shown: true, stats: noteStats(threshold.note) };
  });
  const rows: CompareRow[] = STATS.map(([short, stat]) => {
    const values = entries.map(({ item }, index) => (marked[index].shown ? item.threshold[stat] : null));
    // Values above 200 without a known 200-point scale are not comparable results: shown raw but not coloured.
    const scores = values.map((value, index) => {
      const { item } = entries[index];
      const comparable = isHistorical(entries[index]) ? item.threshold.scale === 200
        : value !== null && (value <= 200 || item.threshold.scale === 200);
      return value !== null && comparable ? value : null;
    });
    return {
      label: `Próg${year ? ` ${year}` : ""} ${short}`,
      scores,
      cells: values.map((value, index) => `${value === null ? MISSING_SCORE : decimal(value)}${marked[index].stats.has(stat) ? NOTE_MARK : ""}`),
    };
  });
  const kinds = new Map<string, number[]>();
  entries.forEach(({ item: { threshold } }, index) => {
    if (!marked[index].shown || !hasNumbers(threshold)) return;
    const kind = threshold.kind === "zakwalifikowani" ? "zakwalifikowanych" : threshold.kind === "przyjeci" ? "przyjętych" : "nieznany";
    kinds.set(kind, [...(kinds.get(kind) ?? []), index + 1]);
  });
  if (kinds.size) {
    notes.unshift(`Rodzaj progu: ${[...kinds].map(([kind, columns]) =>
      `${kind} (kolumn${columns.length > 1 ? "y" : "a"} ${columns.join(", ")})`).join("; ")}.`);
  }
  return { rows, notes };
}

export function compareTable(entries: CompareEntry[], options: CompareOptions = {}): CompareTable {
  const label = (id: string) => options.labels?.[id] ?? id;
  const headers = entries.map(({ school, item }) => `${school.name}: ${item.label}`);
  const thresholds = thresholdRows(entries, headers);
  const THRESHOLDS = "Próg";
  const rows: [string, (entry: CompareEntry) => string][] = [
    ["Szkoła", ({ school }) => school.name],
    ["Dzielnica", ({ school }) => school.district ?? unknown],
    ["Oddział", ({ item }) => item.label],
    ["Kierunek", ({ item }) => (item.tags.length ? item.tags.map(label).join(", ") : unknown)],
    ["Przedmioty rozszerzone / zawód", ({ item }) => item.profile ?? unknown],
    ["Typ oddziału", ({ item }) => item.classType ?? unknown],
    ["Język", ({ item }) => comparisonLanguages(item)],
    ["Klasa dwujęzyczna", ({ item }) => (item.bilingual ? "tak" : "nie")],
    ["Miejsca", ({ item }) => decimal(item.seats)],
    [THRESHOLDS, () => ""],
    ...(options.myPoints != null ? [["Twoje punkty a próg", (entry: CompareEntry) =>
      pointsMargin(options.myPoints, entry.item, isHistorical(entry))!] as [string, (entry: CompareEntry) => string]] : []),
    ["Profil szkoły", ({ school }) => options.profiles?.get(school.id) ?? "za mało progów, by ocenić"],
    ["Dojazd komunikacją", ({ school, travel }) => travelText(school, travel?.transit)],
    ["Dojazd rowerem", ({ school, travel }) => travelText(school, travel?.bike)],
    ["Nabór", ({ item }) => item.schoolYear ?? unknown],
  ];
  // Entries that carry any threshold information, also a kind without a usable number.
  const numeric = entries.filter(({ item: { threshold } }) =>
    threshold.min !== null || threshold.median !== null || threshold.max !== null || threshold.kind !== null);
  const kinds = new Set(numeric.map(({ item }) => item.threshold.kind ?? "nieznany"));
  const years = new Set(numeric.map(({ item }) => item.threshold.year ?? "nieznany"));
  const warnings = [
    kinds.size > 1 ? "Progi zakwalifikowanych i przyjętych (lub o nieznanym rodzaju) to różne wielkości - nie porównuj ich wprost." : null,
    years.size > 1 ? "Progi pochodzą z różnych lat." : null,
    entries.some((entry) => isHistorical(entry) && hasNumbers(entry.item.threshold) && entry.item.threshold.scale !== 200)
      ? "Skala archiwalnych progów nie jest potwierdzona jako 200 punktów; surowe wartości nie są przeliczane ani kolorowane jako porównywalne." : null,
    entries.some(({ school }) => school.provisional) ? "Część danych jest niezweryfikowana (identyfikator wstępny lub niejednoznaczny)." : null,
  ].filter((warning) => warning !== null);
  return {
    headers,
    rows: [
      ...rows.flatMap(([name, cell]) => (name === THRESHOLDS ? thresholds.rows : [{ label: name, cells: entries.map(cell) }])),
      {
        label: "Źródło danych",
        cells: entries.map(({ item }) => recordSourceText(item)),
        sourceUrls: entries.map(({ item }) => item.sourceUrl),
      },
    ],
    warnings,
    notes: thresholds.notes,
    missingThreshold: entries.some(({ item }) => isMissingThreshold(item.threshold)),
  };
}