import { parseResponse, routeQuery, validPoint, type Mode, type Point } from "./route";
import {
  NO_FILTERS, buildSchools, filterSchools, parseEnvelope, thresholdText, travelMinutes,
  type ClassView, type Filters, type SchoolType, type SchoolView, type Travel,
} from "./school-classes";

type Context = { origin: () => Point; departure: () => string; mode: () => Mode };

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

function classItem(item: ClassView): HTMLElement {
  const li = document.createElement("li");
  li.append(text("strong", item.label));
  const dl = document.createElement("dl");
  const rows: [string, string][] = [
    ["Typ oddziału", item.classType ?? "brak danych"],
    ["Profil / zawód", item.profile ?? "brak danych"],
    ["Język", item.languages ?? "brak danych"],
    ["Klasa dwujęzyczna", item.bilingual ? `tak${item.bilingualLanguage ? ` (${item.bilingualLanguage})` : ""}` : "nie"],
    ["Grupy", item.groups === null ? "brak danych" : String(item.groups).replace(".", ",")],
    ["Miejsca", item.seats === null ? "brak danych" : String(item.seats)],
  ];
  for (const [term, value] of rows) dl.append(text("dt", term), text("dd", value));
  li.append(dl, text("p", thresholdText(item.threshold), item.threshold.min === null ? "warning" : "threshold"));
  const meta = [item.schoolYear ? `nabór ${item.schoolYear}` : null, item.retrievedAt ? `pobrano ${item.retrievedAt}` : null]
    .filter((part) => part !== null).join(", ");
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

function travelText(school: SchoolView, travel?: Travel): string {
  if (!travel) return school.lat === null ? "Dojazd: brak współrzędnych szkoły." : "Dojazd: nie obliczono.";
  if ("minutes" in travel) return `Dojazd (szacunek OTP): ${travel.minutes} min.`;
  return travel.status === "nocoords" ? "Dojazd: brak współrzędnych szkoły."
    : travel.status === "noroute" ? "Dojazd: nie znaleziono trasy." : "Dojazd: błąd usługi tras.";
}

function schoolItem(school: SchoolView, travel?: Travel): HTMLElement {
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
  const list = document.createElement("ul");
  list.className = "classes";
  list.append(...school.classes.map(classItem));
  article.append(list);
  return article;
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
  };
}

async function loadFile(path: string, name: string) {
  const response = await fetch(path, { cache: "no-cache" });
  if (!response.ok) throw new Error(response.status === 404 ? "missing" : `HTTP ${response.status}`);
  return parseEnvelope(await response.json(), name);
}

export async function setupClassesView(context: Context) {
  const status = el<HTMLElement>("schools-status");
  const list = el<HTMLUListElement>("schools-list");
  const travelStatus = el<HTMLElement>("travel-status");
  let schools: SchoolView[] = [];
  const travel = new Map<string, Travel>();
  let travelRun: AbortController | undefined;

  function render() {
    const shown = filterSchools(schools, readFilters(), travel);
    status.textContent = `Szkoły: ${shown.length} z ${schools.length}` +
      (shown.length > MAX_RENDERED ? ` (pokazano pierwsze ${MAX_RENDERED}, zawęź filtry).` : ".");
    list.replaceChildren(...shown.slice(0, MAX_RENDERED).map((school) => schoolItem(school, travel.get(school.id))));
  }

  try {
    const classes = await loadFile("/data/classes.json", "classes.json");
    const known = await loadFile("/data/schools.json", "schools.json").catch((error: unknown) => {
      if (error instanceof Error && error.message === "missing") return null;
      throw error;
    });
    schools = buildSchools(known?.records ?? [], classes.records);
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
