import tagConfigFile from "../config/profile-tags.json";
import { NOTE_MARK, compareKey, compareTable, pointsMargin, scoreStyle, toggleCompare, type CompareTable } from "./compare";
import { loadComparedSelection, saveComparedSelection } from "./comparison-storage";
import { missingThresholdNotice } from "./missing-threshold";
import { recordSourceText } from "./provenance";
import { parseTagConfig, type TagConfig } from "./profile-tags";
import { cachedRouteKey, loadCachedRoutes, saveCachedRoute, type CacheKey } from "./route-cache";
import {
  cacheRouteGeometry, itineraryStats, parseResponse, routeGeometryKey, routeQuery, validPoint, type Point,
} from "./route";
import {
  NO_FILTERS, buildSchools, filterSchools, historicalThresholdFilter, isApproximate, isMissingThreshold, latestHistoricalThresholds,
  comparableHistoricalThresholds, compareClassThresholds, locationNote, parseEnvelope, sortSchools, thresholdRange, thresholdText, travelBurden, travelMinutes, travelText,
  type ClassView, type Filters, type SchoolType, type SchoolView, type SortKey, type Travel,
} from "./school-classes";
import type { MapSchool } from "./school-map";
import { schoolSpecialization, type Specialization } from "./specialization";

type MapApi = {
  setCatalog: (points: MapSchool[]) => void;
  onCatalogClick: (handler: (id: string) => void) => void;
  setCompared: (points: { label: string; title: string; color: string; latitude: number; longitude: number }[]) => void;
  setRoutes: (lines: { color: string; mode: "transit" | "bike"; coordinates: [number, number][] }[]) => void;
  fit: (points: Point[]) => void;
  focus: (school: { id: string; name: string; latitude: number; longitude: number }) => void;
};
type Context = {
  origin: () => Point; arrival: () => string | null; graphRevision: () => string | null;
  map: MapApi;
};

const TYPE_LABELS: Record<SchoolType, string> = { liceum: "liceum", technikum: "technikum", branzowa: "szkoła branżowa I stopnia" };
const MAX_RENDERED = 60;
const AUTO_OPEN = 5;
const MAX_CONCURRENT_ROUTES = 10;
const SCALE = 200;
type Commute = Partial<Record<"transit" | "bike", Travel>>;
// Some classes add extra tests above 200 points; the bar clamps them to its end.
const pct = (value: number) => (Math.min(Math.max(value, 0), SCALE) / SCALE) * 100;
function comparisonColor(index: number): string {
  const hue = ((index * 137.508) % 360) / 60;
  const chroma = 0.4;
  const x = chroma * (1 - Math.abs((hue % 2) - 1));
  const match = 0.05;
  const channels = hue < 1 ? [chroma, x, 0]
    : hue < 2 ? [x, chroma, 0]
      : hue < 3 ? [0, chroma, x]
        : hue < 4 ? [0, x, chroma]
          : hue < 5 ? [x, 0, chroma]
            : [chroma, 0, x];
  return `#${channels.map((channel) => Math.round((channel + match) * 255).toString(16).padStart(2, "0")).join("")}`;
}

const el = <T extends HTMLElement>(id: string) => {
  const element = document.getElementById(id);
  if (!element) throw new Error(`Missing element: ${id}`);
  return element as T;
};

function text(tag: string, content: string, className?: string): HTMLElement {
  const element = document.createElement(tag);
  element.textContent = content;
  if (className) element.className = className;
  return element;
}

function appendSourceLink(cell: HTMLElement, url: string | null) {
  if (!url) return;
  const link = document.createElement("a");
  link.href = url;
  link.rel = "noopener noreferrer";
  link.target = "_blank";
  link.textContent = "źródło";
  cell.append(" ", link);
}

const pl = (value: number) => String(Math.round(value * 100) / 100).replace(".", ",");

function chips(ids: string[], config: TagConfig): HTMLElement {
  const box = document.createElement("span");
  box.className = "chips";
  for (const id of ids) {
    const chip = text("span", config.labels[id] ?? id, "chip");
    chip.dataset.direction = id;
    if (config.hints[id]) chip.title = config.hints[id];
    box.append(chip);
  }
  return box;
}

// Threshold range of a school on the 0-200 scale, one dot per class, plus the user's points.
function thresholdBar(classes: ClassView[], myPoints: number | null): HTMLElement {
  const bar = document.createElement("div");
  bar.className = "bar";
  bar.setAttribute("aria-hidden", "true");
  const range = thresholdRange(classes);
  if (range) {
    const span = document.createElement("span");
    span.className = "range";
    span.style.left = `${pct(range.lo)}%`;
    span.style.width = `${Math.max(0.8, pct(range.hi) - pct(range.lo))}%`;
    bar.append(span);
    for (const item of classes) {
      if (item.threshold.min === null) continue;
      const dot = document.createElement("span");
      dot.className = "dot";
      dot.style.left = `${pct(item.threshold.min)}%`;
      bar.append(dot);
    }
  }
  if (myPoints !== null) {
    const mine = document.createElement("span");
    mine.className = "mine";
    mine.style.left = `${pct(myPoints)}%`;
    bar.append(mine);
  }
  return bar;
}

function travelCell(school: SchoolView, travel?: Commute): HTMLElement {
  const cell = document.createElement("span");
  for (const [label, mode] of [["Komunikacja", "transit"], ["Rower", "bike"]] as const) {
    const line = document.createElement("span");
    line.className = "commute-line";
    const result = travel?.[mode];
    line.append(text("span", `${label}: `, "muted"), text("strong", travelText(school, result)));
    if (result && "minutes" in result) {
      const burden = travelBurden(result);
      if (burden) line.append(text("span", ` (${burden})`, `burden ${burden === "łatwy" ? "easy" : burden === "średni" ? "medium" : "hard"}`));
    }
    cell.append(line);
  }
  return cell;
}

type Handlers = {
  isCompared: (school: SchoolView, item: ClassView) => boolean;
  onCompare: (school: SchoolView, item: ClassView, checked: boolean) => void;
  onToggle: (school: SchoolView, open: boolean) => void;
};

function classTable(
  school: SchoolView, total: SchoolView | undefined, handlers: Handlers, config: TagConfig,
  myPoints: number | null, specialization: Specialization | null, historical = false,
): HTMLElement {
  const table = document.createElement("table");
  table.className = "classes";
  const head = document.createElement("tr");
  for (const name of ["Porównaj", "Oddział", "Kierunek", "Przedmioty rozszerzone / zawód", "Języki", "Próg (min · mediana · max)", "Miejsca", "Źródło"]) {
    const th = text("th", name);
    th.setAttribute("scope", "col");
    head.append(th);
  }
  table.createTHead().append(head);
  const body = table.createTBody();
  for (const item of school.classes) {
    const tr = document.createElement("tr");
    const box = document.createElement("input");
    box.type = "checkbox";
    box.checked = handlers.isCompared(school, item);
    box.setAttribute("aria-label", `Porównaj: ${item.label}`);
    box.addEventListener("change", () => handlers.onCompare(school, item, box.checked));
    const pick = document.createElement("td");
    pick.append(box);
    const label = document.createElement("td");
    label.append(text("strong", item.code ?? item.label));
    if (item.code) label.append(text("span", item.label, "muted small"));
    if (historical && item.schoolYear) label.append(text("span", item.schoolYear, "muted small"));
    if (item.classType && item.classType !== "ogolnodostepny") label.append(text("span", item.classType, "badge"));
    const direction = document.createElement("td");
    direction.append(item.tags.length ? chips(item.tags, config) : text("span", "brak danych", "muted"));
    const profile = text("td", item.profile ?? "brak danych", item.profile ? undefined : "muted");
    const languages = text("td", item.languages ?? "brak danych", item.languages ? "small" : "muted");
    const threshold = document.createElement("td");
    if (isMissingThreshold(item.threshold)) {
      threshold.append(text("span", "brak oficjalnego progu", "muted"));
    } else {
      const t = item.threshold;
      const numbers = [t.min, t.median, t.max].map((value) => (value === null ? "-" : pl(value))).join(" · ");
      threshold.append(text("span", t.min === null && t.median === null && t.max === null ? "brak liczby" : numbers, t.min === null ? "warning" : "points"));
      const description = thresholdText(t, historical ? item.schoolYear ?? t.year : t.year, historical);
      threshold.title = description;
      if (historical) threshold.append(text("span", description, "muted small"));
      else if (t.note) threshold.append(text("span", `uwaga: ${t.note}`, "muted small"));
      if (specialization?.standout.includes(item.id)) threshold.append(text("span", "wyraźnie wyżej niż reszta szkoły", "badge hot"));
      const margin = pointsMargin(myPoints, item);
      if (margin && t.min !== null) threshold.append(text("span", margin, myPoints! >= t.min ? "margin ok" : "margin no"));
    }
    const seats = text("td", item.seats === null ? "-" : String(item.seats), item.seats === null ? "muted" : undefined);
    const source = document.createElement("td");
    source.className = "small";
    source.append(text("span", recordSourceText(item), "muted"));
    appendSourceLink(source, item.sourceUrl);
    tr.append(pick, label, direction, profile, languages, threshold, seats, source);
    body.append(tr);
  }
  const wrap = document.createElement("div");
  wrap.className = "classes-wrap";
  wrap.append(table);
  if (total && total.classes.length > school.classes.length) {
    wrap.append(text("p", `Filtry ukrywają ${total.classes.length - school.classes.length} z ${total.classes.length} klas tej szkoły.`, "muted small"));
  }
  return wrap;
}

function schoolRow(
  school: SchoolView, total: SchoolView | undefined, handlers: Handlers, config: TagConfig,
  options: { open: boolean; myPoints: number | null; travel?: Commute; specialization: Specialization | null },
): HTMLElement {
  const row = document.createElement("details");
  row.className = "school-row";
  row.dataset.id = school.id;
  row.open = options.open;
  row.addEventListener("toggle", () => handlers.onToggle(school, row.open));
  const summary = document.createElement("summary");
  const name = document.createElement("div");
  name.className = "col-name";
  name.append(text("h3", school.name));
  const place = [school.schoolType ? TYPE_LABELS[school.schoolType] : "rodzaj nieznany", school.district, school.address ?? school.street]
    .filter((part) => part).join(" · ");
  name.append(text("span", place, "muted small"));
  if (school.addressFromOsm) name.lastElementChild!.setAttribute("title", "Numer i kod pocztowy z OpenStreetMap (© współtwórcy OpenStreetMap) - źródło urzędowe podaje tylko ulicę.");
  if (isApproximate(school)) name.append(text("span", "lokalizacja przybliżona", "badge"));
  if (isApproximate(school)) name.lastElementChild!.setAttribute("title", locationNote(school)!);
  if (school.lat === null) name.append(text("span", "brak lokalizacji", "badge warn"));
  if (school.provisional) name.append(text("span", "Identyfikator wstępny lub niejednoznaczny - dane niezweryfikowane.", "badge warn"));
  if (!school.knownSchool) name.append(text("span", "Szkoły nie ma w schools.json - dane tylko z klas.", "badge warn"));
  const profile = document.createElement("div");
  profile.className = "col-profile";
  const directions = new Map<string, number>();
  for (const item of (total ?? school).classes) for (const tag of item.tags) directions.set(tag, (directions.get(tag) ?? 0) + 1);
  const top = [...directions].sort((a, b) => b[1] - a[1] || config.tags.indexOf(a[0]) - config.tags.indexOf(b[0])).slice(0, 4).map(([id]) => id);
  if (options.specialization) profile.append(text("span", options.specialization.text, `spec ${options.specialization.kind}`));
  if (top.length) profile.append(chips(top, config));
  if (!options.specialization && !top.length) profile.append(text("span", "profil klas nieznany", "muted"));
  const points = document.createElement("div");
  points.className = "col-points";
  const range = thresholdRange((total ?? school).classes);
  const latestArchive = latestHistoricalThresholds(school);
  const archiveYear = latestArchive.map((item) => item.schoolYear ?? item.threshold.year).find((year) => year !== null);
  const comparableArchive = comparableHistoricalThresholds(school);
  const archiveRange = thresholdRange(comparableArchive);
  const archiveApproximate = comparableArchive.some((item) => item.threshold.scale === null);
  const pointsText = range
    ? (range.lo === range.hi ? `${pl(range.lo)} pkt` : `${pl(range.lo)}-${pl(range.hi)} pkt`)
    : archiveRange
      ? `${archiveRange.lo === archiveRange.hi ? `${pl(archiveRange.lo)} pkt` : `${pl(archiveRange.lo)}-${pl(archiveRange.hi)} pkt`} · ${archiveYear ?? "rok nieznany"}${archiveApproximate ? " (orientacyjnie; skala nieznana)" : ""}`
      : archiveYear ? `progi archiwalne ${archiveYear}` : school.historicalClasses.length ? "progi archiwalne" : "brak progów";
  points.append(text("span", pointsText, range || archiveRange ? "points" : "muted"));
  points.append(thresholdBar((total ?? school).classes, options.myPoints));
  const count = text("div", `${school.classes.length}${total && total.classes.length !== school.classes.length ? ` z ${total.classes.length}` : ""} ${school.classes.length === 1 ? "klasa" : "klas"}`, "col-count");
  const travel = document.createElement("div");
  travel.className = "col-travel";
  travel.append(travelCell(school, options.travel));
  summary.append(name, profile, points, count, travel);
  row.append(summary);

  const body = document.createElement("div");
  body.className = "row-body";
  const actions = document.createElement("div");
  actions.className = "row-actions";
  if (school.website) {
    const site = document.createElement("a");
    site.href = school.website;
    site.rel = "noopener noreferrer";
    site.target = "_blank";
    site.textContent = "strona szkoły";
    actions.append(site);
  }
  actions.append(text("span",
    `Komunikacja: ${travelText(school, options.travel?.transit)}; rower: ${travelText(school, options.travel?.bike)}`,
    "muted small"));
  body.append(actions);
  if (school.plan) {
    body.append(text("p", `Plan naboru: ${school.plan.seats ?? "?"} miejsc w ${school.plan.groups === null ? "?" : pl(school.plan.groups)} oddziałach (łącznie).`, "muted small"));
  }
  if (!school.classes.length) {
    body.append(text("p", "Brak opublikowanej aktualnej oferty.", "muted"));
  } else {
    if ((total ?? school).classes.every((item) => isMissingThreshold(item.threshold))) {
      body.append(school.historicalClasses.length
        ? text("p", "Brak oficjalnych progów dla aktualnej oferty. Zobacz progi archiwalne poniżej.", "muted")
        : missingThresholdNotice("p", "warning"));
    }
    body.append(classTable(school, total, handlers, config, options.myPoints, options.specialization));
  }
  if (options.myPoints !== null && !school.classes.some((item) => item.threshold.min !== null)) {
    const archiveFilter = historicalThresholdFilter(school, options.myPoints);
    if (archiveFilter.state !== "none") {
      const period = `${archiveFilter.year ?? "rok nieznany"}; ${archiveFilter.kinds.join(", ") || "rodzaj nieznany"}`;
      const note = archiveFilter.state === "unknown"
        ? `Najnowsze progi archiwalne (${period}) mają nieporównywalną skalę, nieznany rodzaj lub wartość minimalną. Szkoła pozostaje w wynikach; progi nie są przypisane do obecnych oddziałów.`
        : `Moje punkty filtrują szkołę na podstawie najnowszego archiwum (${period}), nie na podstawie progów obecnych oddziałów.`
          + (archiveFilter.hasUnknownScale ? " Nieznaną skalę porównuję orientacyjnie bez przeliczania; wynik może być błędny." : "")
          + (archiveFilter.hasUncomparable ? " Wpisy o innej znanej skali, nieznanym rodzaju lub bez minimum nie są porównywane." : "");
      body.append(text("p", note, archiveFilter.state === "unknown" || archiveFilter.hasUnknownScale ? "warning small" : "muted small"));
    }
  }
  if (school.historicalClasses.length) {
    const archive = document.createElement("section");
    archive.className = "historical-thresholds";
    archive.append(text("h4", "Progi archiwalne"),
      text("p", "Wyniki dawnych oddziałów. Nie są progami aktualnej oferty i nie podlegają jej filtrom.", "muted small"),
      classTable({ ...school, classes: school.historicalClasses }, undefined, handlers, config, null, null, true));
    body.append(archive);
  }
  row.append(body);
  return row;
}

const checked = (id: string) =>
  Array.from(el<HTMLElement>(id).querySelectorAll<HTMLInputElement>("input:checked"), (box) => box.value);

function checkboxes(id: string, options: { value: string; label: string; title?: string }[]) {
  el<HTMLElement>(id).append(...options.map(({ value, label, title }) => {
    const box = document.createElement("input");
    box.type = "checkbox";
    box.value = value;
    const wrapper = document.createElement("label");
    wrapper.className = "inline";
    if (title) wrapper.title = title;
    wrapper.append(box, label);
    return wrapper;
  }));
}

// The school name zooms the map to the school; without coordinates it stays plain text.
function schoolButton(school: SchoolView, onFocus: (school: SchoolView) => void): HTMLElement {
  if (school.lat === null || school.lon === null) {
    const missing = text("span", school.name);
    missing.append(" ", text("span", "brak lokalizacji", "badge warn"));
    return missing;
  }
  const button = text("button", school.name, "link-button");
  button.setAttribute("type", "button");
  button.setAttribute("aria-label", `Pokaż na mapie: ${school.name}`);
  button.addEventListener("click", () => onFocus(school));
  return button;
}

function compareView(
  entries: Parameters<typeof compareTable>[0], options: Parameters<typeof compareTable>[1], onRemove: (index: number) => void,
  onFocus: (school: SchoolView) => void,
) {
  const table = compareTable(entries, options);
  const head = document.createElement("tr");
  head.append(text("th", "Cecha"));
  for (const [index, header] of table.headers.entries()) {
    const cell = document.createElement("th");
    cell.setAttribute("scope", "col");
    cell.append(text("span", String(index + 1), "num"), " ");
    const { school, item } = entries[index];
    cell.append(schoolButton(school, onFocus), `: ${item.label}`);
    cell.style.borderTop = `4px solid ${comparisonColor(index)}`;
    const remove = document.createElement("button");
    remove.type = "button";
    remove.className = "secondary small-button";
    remove.textContent = "Usuń z porównania";
    remove.setAttribute("aria-label", `Usuń z porównania: ${header}`);
    remove.addEventListener("click", () => onRemove(index));
    cell.append(remove);
    head.append(cell);
  }
  const body = table.rows.map((row) => {
    const tr = document.createElement("tr");
    const th = text("th", row.label);
    th.setAttribute("scope", "row");
    tr.append(th, ...row.cells.map((cell, index) => {
      const isTravel = row.label.startsWith("Dojazd");
      // Travel cells show only the minutes; the full description stays in the tooltip.
      const td = text("td", isTravel ? cell.split(" (")[0] : cell);
      if (isTravel) {
        td.title = cell;
        td.classList.add("ellipsis");
      }
      appendSourceLink(td, row.sourceUrls?.[index] ?? null);
      if (row.label === "Język") td.className = "language-lines";
      const value = row.scores?.[index];
      if (row.scores) td.className = "score";
      if (value != null) {
        const style = scoreStyle(value);
        td.style.color = style.color;
        if (style.background) td.style.background = style.background;
      }
      if (row.scores && cell.endsWith(NOTE_MARK)) td.setAttribute("aria-describedby", "compare-notes");
      return td;
    }));
    return tr;
  });
  const notes = table.notes.map((note) => text("li", note));
  if (table.missingThreshold) notes.push(missingThresholdNotice("li", "warning"));
  return { table, head, body, warnings: table.warnings, notes };
}

function readFilters(): Filters {
  const number = (id: string) => {
    const value = el<HTMLInputElement>(id).value.trim();
    return value && Number.isFinite(Number(value)) ? Number(value) : null;
  };
  return {
    ...NO_FILTERS,
    name: el<HTMLInputElement>("f-name").value,
    district: el<HTMLSelectElement>("f-district").value,
    schoolType: el<HTMLSelectElement>("f-type").value as Filters["schoolType"],
    profile: el<HTMLInputElement>("f-profile").value,
    language: el<HTMLInputElement>("f-language").value,
    bilingualOnly: el<HTMLInputElement>("f-bilingual").checked,
    myPoints: number("f-points"),
    hideNoThreshold: el<HTMLInputElement>("f-hide-no-threshold").checked,
    maxTravel: number("f-travel"),
    classType: el<HTMLSelectElement>("f-class-type").value,
    profession: el<HTMLInputElement>("f-profession").value,
    tags: checked("f-tags"),
    subjects: checked("f-subjects"),
    matchAll: el<HTMLSelectElement>("f-match").value === "all",
  };
}

async function loadFile(path: string, name: string) {
  const response = await fetch(path, { cache: "no-cache" });
  if (!response.ok) throw new Error(response.status === 404 ? "missing" : `HTTP ${response.status}`);
  return parseEnvelope(await response.json(), name);
}

export async function setupClassesView(context: Context) {
  const config: TagConfig = parseTagConfig(tagConfigFile);
  const compared: string[] = [];
  const status = el<HTMLElement>("schools-status");
  const list = el<HTMLElement>("schools-list");
  const travelStatus = el<HTMLElement>("travel-status");
  const trayStatus = el<HTMLElement>("tray-status");
  const storageStatus = el<HTMLElement>("comparison-storage-status");
  const compareScroll = el<HTMLDivElement>("compare-scroll");
  const compareScrollLeft = el<HTMLButtonElement>("compare-scroll-left");
  const compareScrollRight = el<HTMLButtonElement>("compare-scroll-right");
  const compareExport = el<HTMLButtonElement>("compare-export");
  const compareExportStatus = el<HTMLElement>("compare-export-status");
  const comparePanel = el<HTMLElement>("compare");
  let schools: SchoolView[] = [];
  const byId = new Map<string, SchoolView>();
  const specializations = new Map<string, Specialization | null>();
  const travel: Record<"transit" | "bike", Map<string, Travel>> = { transit: new Map(), bike: new Map() };
  const selectedTravel = () => travel.transit;
  const routes = new Map<string, [number, number][]>();
  const open = new Set<string>();
  let view: "list" | "compare" = "list";
  let lastMapBounds = "";
  let travelRun: AbortController | undefined;
  let lastComparisonTable: CompareTable | null = null;
  let saveQueue: Promise<void> = Promise.resolve();
  let travelRunning = false;
  const findClass = (school: SchoolView | undefined, classId: string) =>
    school?.classes.find((item) => item.id === classId) ?? school?.historicalClasses.find((item) => item.id === classId);
  const entries = (byClassThreshold = false) => {
    const key = el<HTMLSelectElement>("f-sort").value as SortKey;
    const order = new Map(sortSchools(schools, key, selectedTravel())
      .map((school, index) => [school.id, index]));
    const sortByClass = byClassThreshold && (key === "threshold-desc" || key === "threshold-asc");
    return compared.flatMap((key) => {
      const [schoolId, classId] = JSON.parse(key) as [string, string];
      const school = byId.get(schoolId);
      const item = findClass(school, classId);
      return school && item ? [{ school, item, travel: { transit: travel.transit.get(school.id), bike: travel.bike.get(school.id) } }] : [];
    }).sort((a, b) => sortByClass
      ? compareClassThresholds(a.item.threshold, b.item.threshold, key as "threshold-desc" | "threshold-asc")
      : order.get(a.school.id)! - order.get(b.school.id)!);
  };

  function persistComparison() {
    const snapshot = [...compared];
    storageStatus.textContent = "Zapisywanie zmian porównania w tej przeglądarce…";
    saveQueue = saveQueue.then(() => saveComparedSelection(snapshot)).then(
      () => { storageStatus.textContent = "Wybrane klasy zapisano lokalnie w tej przeglądarce."; },
      (error: unknown) => {
        storageStatus.textContent = `Nie udało się zapisać porównania w przeglądarce: ${error instanceof Error ? error.message : "błąd zapisu"}.`;
      },
    );
  }

  const handlers: Handlers = {
    isCompared: (school, item) => compared.includes(compareKey(school.id, item.id)),
    onCompare: (school, item, on) => {
      const key = compareKey(school.id, item.id);
      if (on !== compared.includes(key)) {
        compared.splice(0, compared.length, ...toggleCompare(compared, key));
        persistComparison();
      }
      trayStatus.textContent = "";
      el<HTMLElement>("compare-status").textContent = "";
      render();
    },
    onToggle: (school, isOpen) => { if (isOpen) open.add(school.id); else open.delete(school.id); },
  };

  function setView(next: "list" | "compare") {
    view = next;
    el<HTMLElement>("tab-list").setAttribute("aria-selected", String(view === "list"));
    el<HTMLElement>("tab-compare").setAttribute("aria-selected", String(view === "compare"));
    render();
  }

  // Distinct compared schools in tray order: map markers and route colours follow this numbering.
  const comparedSchools = () => [...new Map(entries().map(({ school }) => [school.id, school])).values()];
  const updateCompareScrollButtons = () => {
    const maxScroll = compareScroll.scrollWidth - compareScroll.clientWidth;
    compareScrollLeft.disabled = maxScroll <= 1 || compareScroll.scrollLeft <= 1;
    compareScrollRight.disabled = maxScroll <= 1 || compareScroll.scrollLeft >= maxScroll - 1;
  };

  function focusSchool(school: SchoolView) {
    if (school.lat !== null && school.lon !== null) context.map.focus({ id: school.id, name: school.name, latitude: school.lat, longitude: school.lon });
  }

  function renderTray() {
    const current = entries();
    el<HTMLElement>("tray-count").textContent = `(${current.length})`;
    el<HTMLElement>("tab-compare").textContent = `Porównanie (${current.length})`;
    el<HTMLElement>("tray-empty").hidden = current.length > 0;
    const order = comparedSchools().map((school) => school.id);
    el<HTMLElement>("tray-list").replaceChildren(...current.map(({ school, item }, index) => {
      const li = document.createElement("li");
      const number = order.indexOf(school.id);
      const badge = text("span", String(number + 1), "num");
      badge.style.background = comparisonColor(number);
      const name = text("span", "", "tray-name");
      name.append(schoolButton(school, focusSchool), ` - ${item.code ?? item.label}`);
      li.append(badge, name);
      if (item.tags.length) li.append(chips(item.tags.slice(0, 2), config));
      for (const [label, mode] of [["Komunikacja", "transit"], ["Rower", "bike"]] as const) {
        const time = travel[mode].get(school.id);
        if (time && "minutes" in time) {
          const detail = time.onFootOnly ? "tylko pieszo" : mode === "transit" ? travelBurden(time) : "";
          li.append(text("span", `${label}: ${time.minutes} min${detail ? ` (${detail})` : ""}`, "small"));
        }
      }
      const remove = document.createElement("button");
      remove.type = "button";
      remove.className = "secondary small-button";
      remove.textContent = "×";
      remove.setAttribute("aria-label", `Usuń: ${school.name} - ${item.label}`);
      remove.addEventListener("click", () => removeCompared(index));
      li.append(remove);
      return li;
    }));
    for (const id of ["compare-open", "compare-travel", "tray-clear"]) el<HTMLButtonElement>(id).disabled = current.length === 0;
    context.map.setCompared(comparedSchools().flatMap((school, index) => school.lat !== null && school.lon !== null
      ? [{ label: String(index + 1), title: school.name, color: comparisonColor(index), latitude: school.lat, longitude: school.lon }] : []));
    context.map.setRoutes(comparedSchools().flatMap((school, index) => (["transit", "bike"] as const).flatMap((mode) => {
      const coordinates = routes.get(routeGeometryKey(school.id, mode));
      return coordinates ? [{ color: comparisonColor(index), mode, coordinates }] : [];
    })));
  }

  function renderCompare(myPoints: number | null) {
    const current = entries(true);
    comparePanel.hidden = view !== "compare";
    if (!current.length) {
      lastComparisonTable = null;
      compareExport.disabled = true;
      el<HTMLElement>("compare-status").textContent = "Nic nie wybrano. Zaznacz „Porównaj” przy klasach na liście.";
      el<HTMLElement>("compare-warnings").replaceChildren();
      el<HTMLTableSectionElement>("compare-head").replaceChildren();
      el<HTMLTableSectionElement>("compare-body").replaceChildren();
      el<HTMLElement>("compare-notes").replaceChildren();
      requestAnimationFrame(updateCompareScrollButtons);
      return;
    }
    const profiles = new Map([...specializations].flatMap(([id, spec]) => (spec ? [[id, spec.text] as [string, string]] : [])));
    const tableView = compareView(current, { labels: config.labels, profiles, myPoints }, (index) => {
      removeCompared(index, true);
    }, focusSchool);
    lastComparisonTable = tableView.table;
    compareExport.disabled = false;
    if (!trayStatus.textContent) {
      el<HTMLElement>("compare-status").textContent =
        `Porównanie: ${current.length} pozycji. Progi z poprzedniego naboru to kontekst, nie prognoza przyjęcia.`;
    }
    el<HTMLElement>("compare-warnings").replaceChildren(...tableView.warnings.map((warning) => text("li", warning, "warning")));
    el<HTMLTableSectionElement>("compare-head").replaceChildren(tableView.head);
    el<HTMLTableSectionElement>("compare-body").replaceChildren(...tableView.body);
    el<HTMLElement>("compare-notes").replaceChildren(...tableView.notes);
    requestAnimationFrame(updateCompareScrollButtons);
  }

  function removeCompared(index: number, byClassThreshold = false) {
    const entry = entries(byClassThreshold)[index];
    if (!entry) return;
    const key = compareKey(entry.school.id, entry.item.id);
    compared.splice(compared.indexOf(key), 1);
    persistComparison();
    render();
  }

  function render() {
    const filters = readFilters();
    const times = selectedTravel();
    const shown = sortSchools(filterSchools(schools, filters, times), el<HTMLSelectElement>("f-sort").value as SortKey, times, schools);
    status.textContent = `Szkoły: ${shown.length} z ${schools.length}` +
      (shown.length > MAX_RENDERED ? ` (pokazano pierwsze ${MAX_RENDERED}, zawęź filtry).` : ".");
    el<HTMLElement>("points-filter-warning").hidden = filters.myPoints === null;
    list.hidden = view !== "list";
    const head = document.createElement("div");
    head.className = "list-head";
    head.setAttribute("aria-hidden", "true");
    const year = schools.flatMap((school) => school.classes.flatMap((item) => item.threshold.year ?? [])).sort().at(-1);
    for (const name of ["Szkoła", "Profil szkoły", `Progi klas${year ? ` ${year}` : ""} (min. zakwalifikowanych)`, "Klasy", "Dojazd komunikacją i rowerem"]) head.append(text("span", name));
    const autoOpen = shown.length <= AUTO_OPEN;
    list.replaceChildren(head, ...shown.slice(0, MAX_RENDERED).map((school) => schoolRow(school, byId.get(school.id), handlers, config, {
      open: autoOpen || open.has(school.id), myPoints: filters.myPoints,
      travel: { transit: travel.transit.get(school.id), bike: travel.bike.get(school.id) },
      specialization: specializations.get(school.id) ?? null,
    })));
    context.map.setCatalog(shown.map((school) => ({
      id: school.id, name: school.name, schoolType: school.schoolType, latitude: school.lat, longitude: school.lon,
      locationKey: school.locationKey, precision: school.precision,
      detail: [specializations.get(school.id)?.text, (() => { const r = thresholdRange(school.classes); return r ? `progi ${pl(r.lo)}-${pl(r.hi)} pkt` : null; })(),
        isApproximate(school) ? "lokalizacja przybliżona" : null].filter((part) => part).join(" · "),
    })));
    renderTray();
    renderCompare(filters.myPoints);
    const mapSchools = view === "list" ? shown : comparedSchools();
    const points = mapSchools.flatMap((school) => school.lat !== null && school.lon !== null
      ? [{ latitude: school.lat, longitude: school.lon }] : []);
    const origin = context.origin();
    if (validPoint(origin)) points.push(origin);
    const boundsKey = JSON.stringify([view, points.map((point) => `${point.latitude},${point.longitude}`).sort()]);
    if (boundsKey !== lastMapBounds) {
      lastMapBounds = boundsKey;
      context.map.fit(points);
    }
  }

  try {
    const classes = await loadFile("/data/classes.json", "classes.json");
    const known = await loadFile("/data/schools.json", "schools.json").catch((error: unknown) => {
      if (error instanceof Error && error.message === "missing") return null;
      throw error;
    });
    schools = buildSchools(known?.records ?? [], classes.records, config);
    for (const school of schools) {
      byId.set(school.id, school);
      specializations.set(school.id, schoolSpecialization(school.classes, config));
    }
    try {
      const saved = await loadComparedSelection();
      const valid = saved.filter((key) => {
        const [schoolId, classId] = JSON.parse(key) as [string, string];
        return findClass(byId.get(schoolId), classId) !== undefined;
      });
      compared.splice(0, compared.length, ...valid);
      const omitted = saved.length - valid.length;
      storageStatus.textContent = omitted
        ? `Pominięto ${omitted} zapisanych wyborów, których nie ma już w opublikowanych danych.`
        : "Wybrane klasy są zapisywane lokalnie w tej przeglądarce.";
    } catch (error) {
      storageStatus.textContent = `Nie można odczytać zapisanego porównania: ${error instanceof Error ? error.message : "błąd odczytu"}.`;
    }
    const present = new Set(schools.flatMap((school) => school.classes.flatMap((item) => item.tags)));
    checkboxes("f-tags", config.tags.filter((id) => present.has(id)).map((id) => ({ value: id, label: config.labels[id] ?? id, title: config.hints[id] })));
    const codes = new Set(schools.flatMap((school) => school.classes.flatMap((item) => item.subjectCodes ?? [])));
    checkboxes("f-subjects", [...codes].sort((a, b) => (config.subjects[a]?.name ?? a).localeCompare(config.subjects[b]?.name ?? b, "pl"))
      .map((code) => ({ value: code, label: config.subjects[code] ? `${config.subjects[code].name} (${code})` : code })));
    const districts = [...new Set(schools.flatMap((school) => school.district ?? []))].sort((a, b) => a.localeCompare(b, "pl"));
    el<HTMLSelectElement>("f-district").append(...districts.map((district) => {
      const option = document.createElement("option");
      option.value = option.textContent = district;
      return option;
    }));
    el<HTMLElement>("schools-source").textContent =
      `Źródła: ${classes.sources.join(", ") || "nie podano"}; wygenerowano: ${classes.generatedAt ?? "nie podano"}.` +
      (classes.skipped ? ` Pominięto nieprawidłowe rekordy: ${classes.skipped}.` : "") +
      (known ? "" : " Brak schools.json - nazwy szkół niedostępne.");
    render();
  } catch (error) {
    status.textContent = error instanceof Error && error.message === "missing"
      ? "Brak opublikowanych danych o klasach (classes.json). Dane dla Warszawy pojawią się po opublikowaniu artefaktu."
      : `Nie można wczytać danych o klasach: ${error instanceof Error ? error.message : "błąd"}.`;
    return;
  }

  el<HTMLFormElement>("schools-filters").addEventListener("submit", (event) => event.preventDefault());
  el<HTMLFormElement>("schools-filters").addEventListener("input", render);
  el<HTMLSelectElement>("f-sort").addEventListener("change", render);
  el<HTMLButtonElement>("tab-list").addEventListener("click", () => setView("list"));
  el<HTMLButtonElement>("tab-compare").addEventListener("click", () => setView("compare"));
  el<HTMLButtonElement>("compare-open").addEventListener("click", () => setView("compare"));
  el<HTMLButtonElement>("tray-clear").addEventListener("click", () => {
    compared.splice(0);
    trayStatus.textContent = "";
    persistComparison();
    render();
  });
  compareScroll.addEventListener("scroll", updateCompareScrollButtons, { passive: true });
  window.addEventListener("resize", updateCompareScrollButtons);
  compareScrollLeft.addEventListener("click", () => {
    compareScroll.scrollBy({ left: -Math.max(compareScroll.clientWidth * 0.8, 160), behavior: "smooth" });
  });
  compareScrollRight.addEventListener("click", () => {
    compareScroll.scrollBy({ left: Math.max(compareScroll.clientWidth * 0.8, 160), behavior: "smooth" });
  });
  compareExport.addEventListener("click", async () => {
    const table = lastComparisonTable;
    if (!table) return;
    const selected = entries(true);
    compareExportStatus.textContent = "Przygotowuję plik Excel…";
    try {
      const { buildComparisonXlsx } = await import("./comparison-export");
      const workbook = buildComparisonXlsx(table, selected.map(({ school, item }) => ({
        entry: `${school.name}: ${item.label}`,
        source: recordSourceText(item),
        url: item.sourceUrl,
      })));
      const blob = new Blob([workbook], { type: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet" });
      const url = URL.createObjectURL(blob);
      const download = document.createElement("a");
      download.href = url;
      download.download = `porownanie-szkol-${new Date().toISOString().slice(0, 10)}.xlsx`;
      download.click();
      window.setTimeout(() => URL.revokeObjectURL(url), 1000);
      compareExportStatus.textContent = "Przygotowano skoroszyt Excel z porównaniem, uwagami i źródłami.";
    } catch (error) {
      compareExportStatus.textContent = `Nie udało się przygotować pliku Excel: ${error instanceof Error ? error.message : "błąd eksportu"}.`;
    }
  });
  context.map.onCatalogClick((id) => {
    const school = byId.get(id);
    if (!school) return;
    open.add(id);
    // The catalog layer holds only the filtered schools; a row can still be missing past MAX_RENDERED.
    if (!list.querySelector(`[data-id="${CSS.escape(id)}"]`)) {
      el<HTMLInputElement>("f-name").value = school.name;
      render();
    }
    setView("list");
    const row = list.querySelector<HTMLDetailsElement>(`[data-id="${CSS.escape(id)}"]`);
    if (row) { row.open = true; row.scrollIntoView({ behavior: "smooth", block: "start" }); row.querySelector("summary")?.focus(); }
  });

  // One routing request; keeps the geometry so compared schools can be drawn on the map.
  async function routeTo(school: SchoolView, origin: Point, arrival: string, mode: "transit" | "bike", signal: AbortSignal): Promise<Travel> {
    try {
      const query = routeQuery(origin, { latitude: school.lat!, longitude: school.lon! }, arrival, mode);
      const request: RequestInit = {
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ query }), signal,
      };
      let response = await fetch("/otp/gtfs/v1", request);
      for (let retry = 0; response.status === 429 && retry < 8; retry++) {
        await new Promise((resolve) => setTimeout(resolve, Math.min(250 * 2 ** retry, 2000)));
        signal.throwIfAborted();
        response = await fetch("/otp/gtfs/v1", request);
      }
      if (!response.ok) throw new Error("unavailable");
      const itinerary = parseResponse(await response.json(), mode, arrival);
      signal.throwIfAborted();
      const minutes = itinerary ? travelMinutes(itinerary.start, itinerary.end) : null;
      if (!itinerary || minutes === null) return { status: "noroute" };
      cacheRouteGeometry(routes, school.id, mode, itinerary.legs);
      return {
        minutes, ...(mode !== "bike" ? itineraryStats(itinerary) : {}),
        onFootOnly: mode === "transit" && !itinerary.legs.some((leg) => leg.transit),
      };
    } catch (error) {
      if (signal.aborted) throw error;
      return { status: "error" };
    }
  }

  async function computeFor(requests: { school: SchoolView; mode: "transit" | "bike" }[], line: HTMLElement, done: (count: number) => string) {
    travelRun?.abort();
    const controller = new AbortController();
    travelRun = controller;
    travelRunning = true;
    const origin = context.origin();
    const arrival = context.arrival();
    const graph = context.graphRevision();
    const progress = el<HTMLProgressElement>("travel-progress");
    const cacheStatus = el<HTMLElement>("route-cache-status");
    const cacheKey = (school: SchoolView, mode: "transit" | "bike"): CacheKey => ({
      graph: graph!, origin, arrival: arrival!, schoolId: school.id,
      destination: { latitude: school.lat!, longitude: school.lon! }, mode,
    });
    try {
      if (!validPoint(origin) || !arrival) {
        progress.hidden = true;
        line.textContent = !arrival
          ? "Nie można obliczyć dojazdu bez dostępnego dnia w rozkładzie WTP."
          : "Ustaw punkt A, aby automatycznie obliczyć dojazdy.";
        return false;
      }
      if (graph && requests.length) {
        try {
          const cached = await loadCachedRoutes(requests.map(({ school, mode }) => cacheKey(school, mode)));
          if (controller.signal.aborted) return false;
          requests = requests.filter(({ school, mode }) => {
            const route = cached.get(cachedRouteKey(cacheKey(school, mode)));
            if (!route) return true;
            travel[mode].set(school.id, route.travel);
            routes.set(routeGeometryKey(school.id, mode), route.coordinates);
            return false;
          });
          render();
        } catch (error) {
          if (controller.signal.aborted) return false;
          cacheStatus.textContent = `Nie można odczytać zapisanych tras: ${error instanceof Error ? error.message : "błąd odczytu"}.`;
        }
      }
      if (!requests.length) {
        progress.hidden = true;
        line.textContent = done(0);
        return true;
      }
      progress.hidden = false;
      progress.max = requests.length;
      progress.value = 0;
      let next = 0;
      let completed = 0;
      line.textContent = `Obliczam dojazdy: 0 z ${requests.length} tras…`;
      const worker = async () => {
        while (!controller.signal.aborted && next < requests.length) {
          const { school, mode } = requests[next++];
          const result = await routeTo(school, origin, arrival, mode, controller.signal);
          if (controller.signal.aborted) return;
          travel[mode].set(school.id, result);
          if (graph && "minutes" in result) {
            try {
              await saveCachedRoute(cacheKey(school, mode), {
                travel: result, coordinates: routes.get(routeGeometryKey(school.id, mode)) ?? [],
              });
            } catch (error) {
              cacheStatus.textContent = `Nie można zapisać trasy lokalnie: ${error instanceof Error ? error.message : "błąd zapisu"}.`;
            }
          }
          if (controller.signal.aborted) return;
          progress.value = ++completed;
          line.textContent = `Obliczam dojazdy: ${completed} z ${requests.length} tras…`;
          render();
        }
      };
      try {
        await Promise.all(Array.from({ length: Math.min(MAX_CONCURRENT_ROUTES, requests.length) }, worker));
      } catch (error) {
        if (controller.signal.aborted) return false;
        controller.abort();
        line.textContent = `Nie udało się obliczyć dojazdów: ${error instanceof Error ? error.message : "błąd obliczania"}.`;
        return false;
      }
      if (controller.signal.aborted) return false;
      const failures = requests.filter(({ school, mode }) => {
        const result = travel[mode].get(school.id);
        return !!result && "status" in result && result.status === "error";
      }).length;
      line.textContent = `${done(requests.length)}${failures ? ` Nie udało się obliczyć ${failures} tras.` : ""}`;
      return true;
    } finally {
      if (travelRun === controller) travelRunning = false;
    }
  }

  el<HTMLButtonElement>("compare-travel").addEventListener("click", async () => {
    if (travelRunning) {
      trayStatus.textContent = "Automatyczne wyliczanie trwa; wyniki i trasy są uzupełniane na bieżąco.";
      return;
    }
    const all = comparedSchools();
    const targets = all.filter((school) => school.lat !== null && school.lon !== null);
    const missing = all.length - targets.length;
    const modes = ["transit", "bike"] as const;
    const requests = targets.flatMap((school) => [...modes].flatMap((mode) => {
      const cached = travel[mode].get(school.id);
      return cached && "minutes" in cached ? [] : [{ school, mode }];
    }));
    const finished = await computeFor(requests, trayStatus, () =>
      `${targets.length ? "Obliczono dojazdy; czasy są w tabeli porównania." : "Brak tras."}` +
      (missing ? ` ${missing} szkół bez lokalizacji pominięto.` : ""));
    if (finished) {
      render();
    }
  });

  // A new origin or arrival time makes earlier estimates stale.
  const travelKey = () => `${JSON.stringify(context.origin())}|${context.arrival() ?? ""}|${context.graphRevision() ?? ""}`;
  let lastKey = travelKey();
  let startedKey: string | null = null;
  const reset = () => {
    const key = travelKey();
    if (key !== lastKey) {
      lastKey = key;
      startedKey = null;
      travelRun?.abort();
      travelRunning = false;
      for (const times of Object.values(travel)) times.clear();
      routes.clear();
      travelStatus.textContent = "";
      trayStatus.textContent = "";
      const progress = el<HTMLProgressElement>("travel-progress");
      progress.hidden = true;
      progress.value = 0;
      progress.max = 1;
    }
    render();
    const origin = context.origin();
    if (!validPoint(origin)) return;
    if (!context.arrival()) {
      travelStatus.textContent = "Nie można obliczyć dojazdu bez dostępnego dnia w rozkładzie WTP.";
      return;
    }
    if (startedKey === key) return;
    startedKey = key;
    const targets = schools.filter((school) => school.lat !== null && school.lon !== null);
    const requests = targets.flatMap((school) => (["transit", "bike"] as const).map((mode) => ({ school, mode })));
    const withoutCoordinates = schools.length - targets.length;
    void computeFor(requests, travelStatus, () =>
      `Obliczono dojazdy komunikacją i rowerem dla ${targets.length} szkół.` +
      (withoutCoordinates ? ` ${withoutCoordinates} szkół bez lokalizacji pominięto.` : ""));
  };
  document.addEventListener("route-inputs-changed", reset);
  reset();
}
