import tagConfigFile from "../config/profile-tags.json";
import { MAX_COMPARED, compareKey, compareTable, toggleCompare } from "./compare";
import { missingThresholdNotice } from "./missing-threshold";
import { recordSourceText } from "./provenance";
import { parseTagConfig, subjectCode, type TagConfig } from "./profile-tags";
import { parseResponse, routeQuery, validPoint, type Mode, type Point } from "./route";
import {
  NO_FILTERS, buildSchools, filterSchools, isMissingThreshold, parseEnvelope, thresholdText, travelMinutes, travelText,
  type ClassView, type Filters, type SchoolType, type SchoolView, type Travel,
} from "./school-classes";

type Context = {
  origin: () => Point; departure: () => string; mode: () => Mode;
  // Sets the route destination (point B) of the existing route form.
  setDestination: (point: Point, label: string) => void;
};

const TYPE_LABELS: Record<SchoolType, string> = { liceum: "liceum", technikum: "technikum", branzowa: "szkoła branżowa I stopnia" };
const MAX_RENDERED = 50;
const MAX_TRAVEL_REQUESTS = 20;
const REQUEST_GAP_MS = 250;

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

function classItem(item: ClassView, compare: { checked: boolean; onChange: (checked: boolean) => void }): HTMLElement {
  const li = document.createElement("li");
  li.append(text("strong", item.label));
  const toggle = document.createElement("input");
  toggle.type = "checkbox";
  toggle.checked = compare.checked;
  toggle.addEventListener("change", () => compare.onChange(toggle.checked));
  const toggleLabel = document.createElement("label");
  toggleLabel.className = "inline compare-toggle";
  toggleLabel.append(toggle, `Porównaj: ${item.label}`);
  li.append(toggleLabel);
  const dl = document.createElement("dl");
  const rows: [string, string][] = [
    ["Typ oddziału", item.classType ?? "brak danych"],
    ["Profil / zawód", item.profile ?? "brak danych"],
    ["Kategorie profilu", item.subjects === null && !item.tags.length ? "brak danych" : item.tags.join(", ") || "brak kategorii"],
    ["Język", item.languages ?? "brak danych"],
    ["Klasa dwujęzyczna", item.bilingual ? `tak${item.bilingualLanguage ? ` (${item.bilingualLanguage})` : ""}` : "nie"],
    ["Grupy", item.groups === null ? "brak danych" : String(item.groups).replace(".", ",")],
    ["Miejsca", item.seats === null ? "brak danych" : String(item.seats)],
  ];
  for (const [term, value] of rows) dl.append(text("dt", term), text("dd", value));
  li.append(dl, isMissingThreshold(item.threshold) ? missingThresholdNotice("p", "warning")
    : text("p", thresholdText(item.threshold), item.threshold.min === null ? "warning" : "threshold"));
  const meta = [item.schoolYear ? `nabór ${item.schoolYear}` : null, recordSourceText(item)]
    .filter((part) => part !== null).join(". ");
  const note = text("p", meta, "privacy");
  if (item.sourceUrl) {
    const link = document.createElement("a");
    link.href = item.sourceUrl;
    link.rel = "noopener noreferrer";
    link.target = "_blank";
    link.textContent = "źródło";
    note.append(meta ? " · " : "", link);
  }
  li.append(note);
  return li;
}

type Handlers = {
  isCompared: (school: SchoolView, item: ClassView) => boolean;
  onCompare: (school: SchoolView, item: ClassView, checked: boolean) => void;
  onDestination: (school: SchoolView) => void;
};

function schoolItem(school: SchoolView, handlers: Handlers, travel?: Travel): HTMLElement {
  const article = document.createElement("li");
  article.append(text("h3", school.name));
  const place = [school.schoolType ? TYPE_LABELS[school.schoolType] : "rodzaj szkoły nieznany", school.district, school.street]
    .filter((part) => part).join(" · ");
  article.append(text("p", place, "privacy"));
  if (!school.knownSchool) article.append(text("p", "Szkoły nie ma w schools.json - dane tylko z klas.", "warning"));
  if (school.provisional) {
    article.append(text("p", "Identyfikator wstępny lub niejednoznaczny - dane niezweryfikowane.", "warning"));
  }
  article.append(text("p", travelText(school, travel), "privacy"));
  if (school.lat !== null && school.lon !== null) {
    const destination = document.createElement("button");
    destination.type = "button";
    destination.className = "secondary set-destination";
    destination.textContent = `Ustaw jako punkt B: ${school.name}`;
    destination.addEventListener("click", () => handlers.onDestination(school));
    article.append(destination);
  }
  const list = document.createElement("ul");
  list.className = "classes";
  list.append(...school.classes.map((item) => classItem(item, {
    checked: handlers.isCompared(school, item), onChange: (checked) => handlers.onCompare(school, item, checked),
  })));
  article.append(list);
  return article;
}

const checked = (id: string) =>
  Array.from(el<HTMLElement>(id).querySelectorAll<HTMLInputElement>("input:checked"), (box) => box.value);

function checkboxes(id: string, options: { value: string; label: string }[]) {
  el<HTMLElement>(id).append(...options.map(({ value, label }) => {
    const box = document.createElement("input");
    box.type = "checkbox";
    box.value = value;
    const wrapper = document.createElement("label");
    wrapper.className = "inline";
    wrapper.append(box, label);
    return wrapper;
  }));
}

function compareView(entries: Parameters<typeof compareTable>[0], onRemove: (index: number) => void) {
  const table = compareTable(entries);
  const head = document.createElement("tr");
  head.append(text("th", "Cecha"));
  for (const [index, header] of table.headers.entries()) {
    const cell = text("th", header);
    cell.setAttribute("scope", "col");
    const remove = document.createElement("button");
    remove.type = "button";
    remove.className = "secondary";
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
    tr.append(th, ...row.cells.map((cell, index) => row.label === "Próg" && isMissingThreshold(entries[index].item.threshold)
      ? missingThresholdNotice("td", "warning")
      : text("td", cell, row.label === "Próg" && entries[index].item.threshold.min === null ? "warning" : undefined)));
    return tr;
  });
  return { head, body, warnings: table.warnings };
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
  const tagConfig: TagConfig = parseTagConfig(tagConfigFile);
  const compared: string[] = [];
  const status = el<HTMLElement>("schools-status");
  const list = el<HTMLUListElement>("schools-list");
  const travelStatus = el<HTMLElement>("travel-status");
  let schools: SchoolView[] = [];
  const travel = new Map<string, Travel>();
  let travelRun: AbortController | undefined;

  const comparePanel = el<HTMLElement>("compare");
  const handlers: Handlers = {
    isCompared: (school, item) => compared.includes(compareKey(school.id, item.id)),
    onCompare: (school, item, on) => {
      const key = compareKey(school.id, item.id);
      if (on !== compared.includes(key)) {
        const next = toggleCompare(compared, key);
        compared.splice(0, compared.length, ...next);
      }
      render();
      if (on && !compared.includes(key)) {
        comparePanel.hidden = false;
        el<HTMLElement>("compare-status").textContent = `Można porównać najwyżej ${MAX_COMPARED} oddziały naraz. Usuń któryś z porównania.`;
      }
    },
    onDestination: (school) => {
      context.setDestination({ latitude: school.lat!, longitude: school.lon! }, school.name);
      travelStatus.textContent = `Punkt B ustawiony na: ${school.name}. Wyznacz trasę w formularzu powyżej.`;
    },
  };

  function renderCompare() {
    const entries = compared.flatMap((key) => {
      const [schoolId, classId] = JSON.parse(key) as [string, string];
      const school = schools.find((candidate) => candidate.id === schoolId);
      const item = school?.classes.find((candidate) => candidate.id === classId);
      return school && item ? [{ school, item, travel: travel.get(school.id) }] : [];
    });
    comparePanel.hidden = entries.length === 0;
    if (!entries.length) return;
    const view = compareView(entries, (index) => {
      compared.splice(index, 1);
      render();
    });
    el<HTMLElement>("compare-status").textContent =
      `Porównanie: ${entries.length} z ${MAX_COMPARED} oddziałów. Progi z poprzedniego naboru to kontekst, nie prognoza przyjęcia.`;
    el<HTMLElement>("compare-warnings").replaceChildren(...view.warnings.map((warning) => text("li", warning, "warning")));
    el<HTMLTableSectionElement>("compare-head").replaceChildren(view.head);
    el<HTMLTableSectionElement>("compare-body").replaceChildren(...view.body);
  }

  function render() {
    const shown = filterSchools(schools, readFilters(), travel);
    status.textContent = `Szkoły: ${shown.length} z ${schools.length}` +
      (shown.length > MAX_RENDERED ? ` (pokazano pierwsze ${MAX_RENDERED}, zawęź filtry).` : ".");
    list.replaceChildren(...shown.slice(0, MAX_RENDERED).map((school) => schoolItem(school, handlers, travel.get(school.id))));
    renderCompare();
  }

  try {
    const classes = await loadFile("/data/classes.json", "classes.json");
    const known = await loadFile("/data/schools.json", "schools.json").catch((error: unknown) => {
      if (error instanceof Error && error.message === "missing") return null;
      throw error;
    });
    schools = buildSchools(known?.records ?? [], classes.records, tagConfig);
    const subjectCodes = new Map<string, string>();
    for (const school of schools) for (const item of school.classes) for (const subject of item.subjects ?? []) {
      subjectCodes.set(subjectCode(subject), subject);
    }
    checkboxes("f-tags", tagConfig.tags.map((tag) => ({ value: tag, label: tag })));
    checkboxes("f-subjects", [...subjectCodes].sort(([, a], [, b]) => a.localeCompare(b, "pl")).map(([code, subject]) => ({
      value: code, label: tagConfig.subjects[code] ? `${tagConfig.subjects[code].name} (${subject})` : subject,
    })));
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

  async function computeTravel() {
    travelRun?.abort();
    const controller = new AbortController();
    travelRun = controller;
    const origin = context.origin();
    const date = new Date(context.departure());
    if (!validPoint(origin) || Number.isNaN(date.getTime())) {
      travelStatus.textContent = "Ustaw punkt A i datę wyjazdu, aby obliczyć dojazd.";
      return;
    }
    const targets = filterSchools(schools, { ...readFilters(), maxTravel: null }, travel)
      .filter((school) => school.lat !== null && school.lon !== null && !travel.has(school.id))
      .slice(0, MAX_TRAVEL_REQUESTS);
    for (const [index, school] of targets.entries()) {
      if (controller.signal.aborted) return;
      travelStatus.textContent = `Obliczam dojazd: ${index + 1} z ${targets.length}…`;
      try {
        const query = routeQuery(origin, { latitude: school.lat!, longitude: school.lon! }, date.toISOString(), context.mode());
        const response = await fetch("/otp/gtfs/v1", {
          method: "POST", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ query }), signal: controller.signal,
        });
        if (!response.ok) throw new Error("unavailable");
        const itinerary = parseResponse(await response.json(), context.mode(), date.toISOString());
        const minutes = itinerary ? travelMinutes(itinerary.start, itinerary.end) : null;
        travel.set(school.id, minutes === null ? { status: "noroute" } : { minutes });
      } catch {
        if (controller.signal.aborted) return;
        travel.set(school.id, { status: "error" });
      }
      render();
      await new Promise((resolve) => setTimeout(resolve, REQUEST_GAP_MS));
    }
    travelStatus.textContent = targets.length
      ? `Obliczono dojazd dla ${targets.length} szkół (maksymalnie ${MAX_TRAVEL_REQUESTS} naraz). Filtr czasu nie wyklucza szkół bez obliczonego dojazdu.`
      : "Brak szkół ze współrzędnymi do obliczenia (albo wszystkie już obliczone).";
  }
  el<HTMLButtonElement>("compute-travel").addEventListener("click", () => void computeTravel());
  // A new origin, date or mode makes earlier estimates stale (main.ts announces changes, also programmatic ones).
  const travelKey = () => `${JSON.stringify(context.origin())}|${context.departure()}|${context.mode()}`;
  let lastKey = travelKey();
  const reset = () => {
    if (travelKey() === lastKey) return;
    lastKey = travelKey();
    travelRun?.abort();
    travel.clear();
    travelStatus.textContent = "";
    render();
  };
  document.addEventListener("route-inputs-changed", reset);
}
