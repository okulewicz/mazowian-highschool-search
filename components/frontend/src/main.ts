import maplibregl from "maplibre-gl";
import { BASEMAP_ID, BASEMAP_LAYER, basemapSource, tileVersion } from "./basemap";
import { Protocol } from "pmtiles";
import { LABEL_LAYERS, labelSource } from "./map-style";
import { formatVersion } from "./version";
import { arrivalTimestamp, validPoint, type Point } from "./route";
import { oldestTuesdayForWtp, scheduleSummary } from "./sources";
import { MIN_QUERY_LENGTH, normalizeQuery, searchAddress, type Candidate } from "./geocode";
import { schoolCoverageLines, schoolCoverageSource, wtpCoverageRing } from "./coverage";
import { setupClassesView } from "./classes-view";
import { setColumnCollapsed, setupColumns } from "./columns";
import { groupMapSchools, MAP_SCHOOL_TYPES, type MapSchool } from "./school-map";
import { loadSchoolManifest, renderProvenance } from "./provenance-view";
import { setupSupportNudge } from "./support-nudge";
import "./style.css";

setupSupportNudge();

const byId = <T extends HTMLElement>(id: string): T => {
  const element = document.getElementById(id);
  if (!element) throw new Error(`Missing element: ${id}`);
  return element as T;
};
const input = (id: string) => byId<HTMLInputElement>(id);
const mapStatus = byId<HTMLElement>("map-status");
byId<HTMLElement>("app-version").textContent = formatVersion((import.meta as unknown as { env: Record<string, string | undefined> }).env.VITE_APP_VERSION);
const arrival = input("arrival");
const arrivalDateNote = byId<HTMLElement>("arrival-date-note");
let scheduleSources: Record<string, unknown>[] | undefined;
let transportManifest: unknown = null;
let travelDate: string | null = null;
let graphRevision: string | null = null;
let metadataReady = false;
arrival.value = "07:50";
const arrivalTime = () => metadataReady && travelDate && arrival.value ? arrivalTimestamp(travelDate, arrival.value) : null;

async function showSources() {
  const output = byId<HTMLElement>("sources");
  const validity = byId<HTMLElement>("schedule-validity");
  try {
    const response = await fetch("/sources/manifest.json");
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    const manifest: unknown = await response.json();
    if (!manifest || typeof manifest !== "object" || !("sources" in manifest) || !Array.isArray(manifest.sources)) {
      throw new Error("Nieprawidłowy manifest");
    }
    const sources: Record<string, unknown>[] = manifest.sources.map((source: unknown) => {
      if (!source || typeof source !== "object") throw new Error("Nieprawidłowe źródło");
      return source as Record<string, unknown>;
    });
    scheduleSources = sources;
    transportManifest = manifest;
    showWtpCoverage(manifest);
    travelDate = oldestTuesdayForWtp(sources);
    arrivalDateNote.textContent = travelDate
      ? `Wyliczanie wg daty: ${travelDate} (najstarszy wtorek w rozkładzie WTP).`
      : "Nie można ustalić daty: manifest nie zawiera prawidłowego zakresu WTP. Użyj lokalnej konfiguracji z WTP (np. docker-compose.wtp.yml).";
    output.textContent = sources.map((fields) =>
      ["id", "attribution", "source_url", "retrieved_at", "source_last_modified", "license", "terms_url", "approval_note", "service_valid_from", "service_valid_to", "feed_attributions"]
        .flatMap((key) => typeof fields[key] === "string" ? [`${key}: ${fields[key]}`] : [])
        .join("\n")
    ).join("\n\n");
    validity.textContent = scheduleSummary(sources, travelDate ?? "");
  } catch (error) {
    travelDate = null;
    showWtpCoverage(null);
    arrivalDateNote.textContent = "Nie można ustalić daty: manifest rozkładów WTP jest niedostępny. Sprawdź lokalne dane i konfigurację z WTP (np. docker-compose.wtp.yml).";
    output.textContent = `Nie można wczytać informacji o źródłach: ${error instanceof Error ? error.message : "błąd"}`;
    validity.textContent = "Nie można sprawdzić ważności rozkładów.";
  }
  try {
    const response = await fetch("/routing/graph-manifest.json", { cache: "no-store" });
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    const graph: unknown = await response.json();
    if (!graph || typeof graph !== "object" || !("graph_sha256" in graph) ||
        typeof graph.graph_sha256 !== "string" || !/^[0-9a-f]{64}$/.test(graph.graph_sha256) ||
        !("transport_snapshot_id" in graph) || typeof graph.transport_snapshot_id !== "string" ||
        !transportManifest || typeof transportManifest !== "object" || !("snapshot_id" in transportManifest) ||
        graph.transport_snapshot_id !== transportManifest.snapshot_id) {
      throw new Error("wersja grafu i danych transportowych jest niezgodna lub nieznana");
    }
    graphRevision = graph.graph_sha256;
  } catch (error) {
    graphRevision = null;
    byId<HTMLElement>("route-cache-status").textContent =
      `Nie można użyć zapisanych tras: ${error instanceof Error ? error.message : "błąd wersji grafu"}.`;
  }
  metadataReady = true;
  document.dispatchEvent(new Event("route-inputs-changed"));
}
void showSources().then(async () => renderProvenance(await loadSchoolManifest(), transportManifest));

const tileManifestVersion = fetch("/tiles/manifest.json", { cache: "no-cache" })
  .then(async (response) => {
    if (!response.ok) throw new Error("Tile manifest unavailable");
    const version = tileVersion(await response.json());
    if (!version) throw new Error("Invalid tile version");
    return version;
  })
  .catch(() => {
    mapStatus.textContent = "Nie można sprawdzić wersji mapy; podkład mapy jest niedostępny.";
    return null;
  });
const protocol = new Protocol();
maplibregl.addProtocol("pmtiles", protocol.tile);
const map = new maplibregl.Map({
  container: "map",
  center: [21.0122, 52.2297],
  zoom: 9,
  style: {
    version: 8,
    glyphs: `${window.location.origin}/fonts/{fontstack}/{range}.pbf`,
    sources: {},
    layers: [{ id: "background", type: "background", paint: { "background-color": "#f5f2e9" } }],
  },
});
let styleReady = false;
map.once("load", () => { styleReady = true; });
// The basemap geometry is rendered into raster tiles by the server and sits directly above the background, below
// all overlays. Text stays vector (PMTiles) so labels are placed once for the whole view, not once per tile.
void Promise.all([tileManifestVersion, new Promise<void>((resolve) => map.once("load", () => resolve()))]).then(([version]) => {
  if (!version) return;
  // Overlays may already exist when the manifest arrives late; the basemap and labels must stay below the first of them.
  const before = map.getLayer("coverage-wtp") ? "coverage-wtp" : undefined;
  map.addSource(BASEMAP_ID, basemapSource(version, window.location.origin, window.devicePixelRatio >= 1.5));
  map.addLayer(BASEMAP_LAYER, before);
  map.addSource("local", labelSource(`pmtiles://${window.location.origin}/tiles/versions/${version}/map.pmtiles`));
  for (const layer of LABEL_LAYERS) map.addLayer(layer, before);
});
map.addControl(new maplibregl.NavigationControl(), "top-right");
map.on("error", () => { mapStatus.textContent = "Nie można wczytać lokalnej mapy. Sprawdź, czy wygenerowano kafelki."; });

let origin: Point = { latitude: NaN, longitude: NaN };
let originMarker: maplibregl.Marker | undefined;
const invalidateRoute = () => queueMicrotask(() => document.dispatchEvent(new Event("route-inputs-changed")));

function setOrigin(value: Point) {
  origin = { latitude: Number(value.latitude.toFixed(6)), longitude: Number(value.longitude.toFixed(6)) };
}

const ORIGIN_KEY = "mazowian-origin-v1";
const originStorageStatus = byId<HTMLElement>("origin-storage-status");
function saveOrigin(label?: string) {
  try {
    if (validPoint(origin)) localStorage.setItem(ORIGIN_KEY, JSON.stringify({ ...origin, ...(label ? { label } : {}) }));
    else localStorage.removeItem(ORIGIN_KEY);
    originStorageStatus.textContent = "";
  } catch (error) {
    originStorageStatus.textContent = `Nie można zapisać punktu A w przeglądarce: ${error instanceof Error ? error.message : "błąd zapisu"}.`;
  }
}

try {
  const saved = localStorage.getItem(ORIGIN_KEY);
  if (saved !== null) {
    const value: unknown = JSON.parse(saved);
    if (!value || typeof value !== "object" || !("latitude" in value) || !("longitude" in value) ||
        typeof value.latitude !== "number" || typeof value.longitude !== "number" ||
        !validPoint({ latitude: value.latitude, longitude: value.longitude }) ||
        ("label" in value && typeof value.label !== "string")) {
      throw new Error("nieprawidłowy format zapisanego punktu");
    }
    setOrigin({ latitude: value.latitude, longitude: value.longitude });
    input("from-query").value = "label" in value && typeof value.label === "string"
      ? value.label : `${value.latitude.toFixed(6)}, ${value.longitude.toFixed(6)}`;
  }
} catch (error) {
  originStorageStatus.textContent = `Nie można odczytać punktu A z przeglądarki: ${error instanceof Error ? error.message : "błąd odczytu"}.`;
}

function updateMarkers() {
  originMarker?.remove();
  originMarker = undefined;
  if (!validPoint(origin)) return;
  const element = document.createElement("div");
  element.className = "marker";
  element.textContent = "A";
  originMarker = new maplibregl.Marker({ element }).setLngLat([origin.longitude, origin.latitude]).addTo(map);
}

function setupSearch() {
  const query = input("from-query");
  const statusLine = byId<HTMLElement>("from-status");
  const results = byId<HTMLUListElement>("from-results");
  let timer: ReturnType<typeof setTimeout> | undefined;
  let request: AbortController | undefined;

  function choose(candidate: Candidate) {
    invalidateRoute();
    setOrigin(candidate);
    query.value = candidate.label;
    saveOrigin(candidate.label);
    updateMarkers();
    results.replaceChildren();
    statusLine.textContent = "";
  }

  async function search() {
    request?.abort();
    results.replaceChildren();
    const text = normalizeQuery(query.value);
    if (text.length < MIN_QUERY_LENGTH) {
      statusLine.textContent = text ? `Wpisz co najmniej ${MIN_QUERY_LENGTH} znaki albo wskaż punkt na mapie.` : "";
      return;
    }
    const controller = new AbortController();
    request = controller;
    statusLine.textContent = "Szukam…";
    try {
      const result = await searchAddress(text, controller.signal);
      if (controller.signal.aborted) return;
      if (result.kind === "unavailable") {
        statusLine.textContent = "Wyszukiwanie adresów i miejsc jest niedostępne. Wskaż punkt na mapie.";
      } else if (result.kind === "error") {
        statusLine.textContent = "Nie udało się wyszukać. Spróbuj ponownie albo wskaż punkt na mapie.";
      } else if (result.items.length === 0) {
        statusLine.textContent = "Nie znaleziono adresu ani miejsca. Sprawdź pisownię albo wskaż punkt na mapie.";
      } else {
        statusLine.textContent = result.items.length === 1
          ? "Znaleziono 1 wynik. Potwierdź go, aby ustawić punkt A."
          : `Znaleziono ${result.items.length} wyników. Wybierz właściwy, aby ustawić punkt A.`;
        for (const candidate of result.items) {
          const item = document.createElement("li");
          const button = document.createElement("button");
          button.type = "button";
          button.textContent = candidate.label;
          button.addEventListener("click", () => choose(candidate));
          item.append(button);
          results.append(item);
        }
      }
    } catch (error) {
      if (!controller.signal.aborted) {
        statusLine.textContent = `Nie udało się wyszukać: ${error instanceof Error ? error.message : "błąd"}.`;
      }
    }
  }

  byId<HTMLFormElement>("from-search").addEventListener("submit", (event) => {
    event.preventDefault();
    clearTimeout(timer);
    void search();
  });
  query.addEventListener("input", () => {
    clearTimeout(timer);
    request?.abort();
    results.replaceChildren();
    statusLine.textContent = "";
    if (validPoint(origin)) {
      origin = { latitude: NaN, longitude: NaN };
      saveOrigin();
      updateMarkers();
      invalidateRoute();
    }
    timer = setTimeout(() => void search(), 500);
  });
  byId<HTMLButtonElement>("clear-origin").addEventListener("click", () => {
    clearTimeout(timer);
    request?.abort();
    results.replaceChildren();
  });
}

setupSearch();

map.on("click", (event) => {
  if (map.getLayer("catalog") && map.queryRenderedFeatures(event.point, { layers: ["catalog"] }).length) return;
  invalidateRoute();
  setOrigin({ latitude: event.lngLat.lat, longitude: event.lngLat.lng });
  input("from-query").value = `${origin.latitude.toFixed(6)}, ${origin.longitude.toFixed(6)}`;
  saveOrigin();
  updateMarkers();
  byId<HTMLElement>("from-status").textContent = "";
});
arrival.addEventListener("change", invalidateRoute);
arrival.addEventListener("change", () => {
  if (scheduleSources) byId<HTMLElement>("schedule-validity").textContent = scheduleSummary(scheduleSources, travelDate ?? "");
});
byId<HTMLButtonElement>("clear-origin").addEventListener("click", () => {
  invalidateRoute();
  origin = { latitude: NaN, longitude: NaN };
  input("from-query").value = "";
  byId<HTMLElement>("from-status").textContent = "";
  saveOrigin();
  updateMarkers();
});
updateMarkers();

// Map layers driven by the school list: catalog schools, numbered compared schools and their routes.
// isStyleLoaded() turns false again while sources load, so a flag set on the first load event is used instead.
const whenStyle = (action: () => void) => (styleReady ? action() : map.once("load", action));
const emptyCollection = (): GeoJSON.FeatureCollection => ({ type: "FeatureCollection", features: [] });
let catalogClick: ((id: string) => void) | undefined;
const schoolIcons = [
    ["liceum", "#147a45"], ["technikum", "#b85b00"], ["branzowa", "#b12744"], ["unknown", "#626b75"],
  ].map(([type, color]) => {
    const canvas = document.createElement("canvas");
    canvas.width = canvas.height = 64;
    const context = canvas.getContext("2d");
    if (!context) throw new Error("Nie można przygotować ikon szkół na mapie.");
    context.fillStyle = color;
    context.beginPath();
    context.arc(32, 32, 30, 0, Math.PI * 2);
    context.fill();
    context.strokeStyle = "#fff";
    context.fillStyle = "#fff";
    context.lineWidth = 4;
    context.lineCap = "round";
    context.lineJoin = "round";
    if (type === "liceum") {
      context.beginPath();
      context.moveTo(9, 26); context.lineTo(32, 16); context.lineTo(55, 26);
      context.lineTo(32, 36); context.closePath(); context.fill();
      context.beginPath();
      context.moveTo(19, 34); context.lineTo(19, 42); context.quadraticCurveTo(32, 51, 45, 42);
      context.lineTo(45, 34); context.moveTo(54, 28); context.lineTo(54, 40); context.stroke();
    } else if (type === "technikum") {
      context.beginPath();
      for (let i = 0; i < 16; i++) {
        const angle = i * Math.PI / 8;
        const radius = i % 2 === 0 ? 22 : 17;
        const x = 32 + Math.cos(angle) * radius, y = 32 + Math.sin(angle) * radius;
        if (i === 0) context.moveTo(x, y); else context.lineTo(x, y);
      }
      context.closePath(); context.fill();
      context.fillStyle = color;
      context.beginPath(); context.arc(32, 32, 7, 0, Math.PI * 2); context.fill();
    } else if (type === "branzowa") {
      context.lineWidth = 7;
      context.beginPath(); context.moveTo(20, 49); context.lineTo(43, 23); context.stroke();
      context.lineWidth = 8;
      context.beginPath(); context.moveTo(32, 15); context.lineTo(50, 30); context.stroke();
    } else {
      context.font = "bold 40px sans-serif";
      context.textAlign = "center";
      context.textBaseline = "middle";
      context.fillText("?", 32, 34);
    }
    const legend = document.querySelector<HTMLElement>(`[data-school-symbol="${type}"]`);
    if (!legend) throw new Error(`Brak symbolu legendy: ${type}`);
    legend.style.backgroundImage = `url("${canvas.toDataURL()}")`;
    return { type, color, canvas, image: context.getImageData(0, 0, 64, 64) };
  });
const schoolIconVariants = new Map(schoolIcons.map((icon) => [icon.type, icon]));
for (let mask = 1; mask < 1 << MAP_SCHOOL_TYPES.length; mask++) {
  const types = MAP_SCHOOL_TYPES.filter((_, index) => mask & (1 << index));
  if (types.length < 2) continue;
  const canvas = document.createElement("canvas");
  canvas.width = canvas.height = 64;
  const context = canvas.getContext("2d");
  if (!context) throw new Error("Nie można przygotować ikon wspólnych lokalizacji.");
  context.beginPath(); context.arc(32, 32, 30, 0, Math.PI * 2); context.clip();
  const width = 64 / types.length;
  types.forEach((type, index) => {
    const icon = schoolIconVariants.get(type)!;
    context.fillStyle = icon.color;
    context.fillRect(index * width, 0, width, 64);
    context.drawImage(icon.canvas, index * width, (64 - width) / 2, width, width);
  });
  const type = types.join("-");
  schoolIconVariants.set(type, { type, color: "", canvas, image: context.getImageData(0, 0, 64, 64) });
}
type PopupSchool = Pick<MapSchool, "id" | "name" | "detail">;
let schoolPopup: maplibregl.Popup | null = null;
let activeSchoolPopup: {
  schools: PopupSchool[];
  coordinates: [number, number];
  followsCatalog: boolean;
} | null = null;
// One popup at a time, shared by map clicks and "focus on school" actions.
function openSchoolPopup(schools: PopupSchool[], coordinates: [number, number], followsCatalog = true) {
  activeSchoolPopup = { schools, coordinates, followsCatalog };
  const compact = !document.body.classList.contains("map-expanded");
  const box = document.createElement("div");
  if (!compact && schools.length > 1) box.append(Object.assign(document.createElement("p"), {
    textContent: "Wspólny adres; przynależność do zespołu nie jest potwierdzona.",
  }));
  for (const school of schools) {
    const entry = compact ? document.createElement("div") : box;
    if (compact) entry.className = "map-popup-school";
    entry.append(Object.assign(document.createElement("strong"), { textContent: school.name }));
    if (!compact && school.detail) entry.append(Object.assign(document.createElement("p"), { textContent: school.detail }));
    const show = Object.assign(document.createElement("button"), {
      type: "button", textContent: compact ? "Pokaż klasy" : "Pokaż w tabeli", className: "secondary",
    });
    show.addEventListener("click", () => catalogClick?.(school.id));
    entry.append(show);
    if (compact) box.append(entry);
  }
  schoolPopup?.remove();
  schoolPopup = new maplibregl.Popup({ maxWidth: "280px" }).setLngLat(coordinates).setDOMContent(box).addTo(map);
}
let catalogGroups: ReturnType<typeof groupMapSchools> = [];
whenStyle(() => {
  for (const { type, image } of schoolIconVariants.values()) map.addImage(`school-${type}`, image, { pixelRatio: 2 });
  map.addSource("catalog", { type: "geojson", data: emptyCollection() });
  map.addSource("coverage-wtp", { type: "geojson", data: emptyCollection() });
  map.addLayer({ id: "coverage-wtp", type: "line", source: "coverage-wtp",
    paint: { "line-color": "#7b3fa0", "line-width": 1.2, "line-opacity": 0.9, "line-dasharray": [4, 2] } });
  map.addSource("coverage-schools", { type: "geojson", data: emptyCollection() });
  map.addLayer({ id: "coverage-schools", type: "line", source: "coverage-schools",
    paint: { "line-color": "#0b7a75", "line-width": 1.2, "line-opacity": 0.9 } });
  map.addLayer({ id: "catalog", type: "symbol", source: "catalog", layout: {
    "icon-image": ["concat", "school-", ["get", "schoolType"]],
    "icon-size": ["interpolate", ["linear"], ["zoom"], 9, 0.6, 14, 1],
    "icon-allow-overlap": true,
  } });
  map.addSource("compare-routes", { type: "geojson", data: emptyCollection() });
  map.addLayer({ id: "compare-routes", type: "line", source: "compare-routes",
    filter: ["==", ["get", "mode"], "transit"],
    paint: { "line-color": ["get", "color"], "line-width": 4, "line-opacity": 0.85 } });
  map.addLayer({ id: "compare-bike-routes", type: "line", source: "compare-routes",
    filter: ["==", ["get", "mode"], "bike"],
    paint: { "line-color": ["get", "color"], "line-width": 4, "line-opacity": 0.85, "line-dasharray": [2, 2] } });
  map.on("click", "catalog", (event) => {
    const feature = event.features?.[0];
    const raw = feature?.properties?.schools;
    if (typeof raw !== "string" || feature?.geometry.type !== "Point") return;
    openSchoolPopup(JSON.parse(raw) as PopupSchool[], feature.geometry.coordinates as [number, number]);
  });
  map.on("mouseenter", "catalog", () => { map.getCanvas().style.cursor = "pointer"; });
  map.on("mouseleave", "catalog", () => { map.getCanvas().style.cursor = ""; });
});

let comparedMarkers: maplibregl.Marker[] = [];

// Thin outlines of where data exists: the WTP stop hull and the powiaty with downloaded school data.
function setCoverage(sourceId: string, geometry: GeoJSON.Geometry | null) {
  whenStyle(() => (map.getSource(sourceId) as maplibregl.GeoJSONSource | undefined)?.setData(
    geometry ? { type: "Feature", properties: {}, geometry } : emptyCollection()));
}
const coverageWtpLegend = byId<HTMLElement>("coverage-wtp-legend");
const coverageSchoolsLegend = byId<HTMLElement>("coverage-schools-legend");
// The legend entry always stays visible; a missing outline is explained there instead of failing silently.
function setLegend(element: HTMLElement, available: boolean, label: string, missing: string) {
  element.hidden = false;
  element.classList.toggle("coverage-missing", !available);
  element.lastChild!.textContent = available ? label : missing;
}
function showWtpCoverage(manifest: unknown) {
  const ring = wtpCoverageRing(manifest && typeof manifest === "object" && "sources" in manifest ? manifest.sources : null);
  setCoverage("coverage-wtp", ring && { type: "LineString", coordinates: ring });
  setLegend(coverageWtpLegend, !!ring, "zasięg danych WTP", "brak danych o zasięgu WTP (obrys niedostępny)");
}
async function showSchoolCoverage() {
  try {
    const response = await fetch("/boundaries/coverage.geojson", { cache: "no-cache" });
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    const collection: unknown = await response.json();
    const lines = schoolCoverageLines(collection);
    const source = schoolCoverageSource(collection);
    if (!lines || !source) throw new Error("nieprawidłowy plik");
    setCoverage("coverage-schools", { type: "MultiLineString", coordinates: lines });
    setLegend(coverageSchoolsLegend, true, "powiaty z pobranymi danymi szkół (granice: GUGiK PRG)", "");
    coverageSchoolsLegend.title = `${source.attribution} Pobrano: ${source.retrievedAt}.`;
  } catch {
    setCoverage("coverage-schools", null);
    setLegend(coverageSchoolsLegend, false, "", "brak obrysu powiatów z danymi szkół (uruchom zadanie boundaries)");
  }
}
void showSchoolCoverage();
const SCHOOL_FOCUS_ZOOM = 15;
const schoolMap = {
  setCatalog(points: MapSchool[]) {
    const groups = groupMapSchools(points);
    catalogGroups = groups;
    if (activeSchoolPopup?.followsCatalog) {
      const visibleIds = new Set(points.map(({ id }) => id));
      if (activeSchoolPopup.schools.some(({ id }) => !visibleIds.has(id))) {
        schoolPopup?.remove();
        schoolPopup = null;
        activeSchoolPopup = null;
      }
    }
    whenStyle(() => (map.getSource("catalog") as maplibregl.GeoJSONSource | undefined)?.setData({
      type: "FeatureCollection",
      features: groups.map(({ items, types, latitude, longitude }) => ({
        type: "Feature", properties: {
          schools: JSON.stringify(items.map(({ id, name, detail }) => ({ id, name, detail }))), schoolType: types.join("-"),
        }, geometry: { type: "Point", coordinates: [longitude, latitude] },
      })),
    }));
  },
  onCatalogClick(handler: (id: string) => void) { catalogClick = handler; },
  setCompared(points: { label: string; title: string; color: string; latitude: number; longitude: number }[]) {
    comparedMarkers.forEach((marker) => marker.remove());
    comparedMarkers = points.map(({ label, title, color, latitude, longitude }) => {
      const element = document.createElement("div");
      element.className = "marker compared";
      element.style.background = color;
      element.textContent = label;
      element.title = title;
      return new maplibregl.Marker({ element }).setLngLat([longitude, latitude]).addTo(map);
    });
  },
  setRoutes(lines: { color: string; mode: "transit" | "bike"; coordinates: [number, number][] }[]) {
    whenStyle(() => (map.getSource("compare-routes") as maplibregl.GeoJSONSource | undefined)?.setData({
      type: "FeatureCollection",
      features: lines.filter((line) => line.coordinates.length >= 2).map(({ color, mode, coordinates }) => ({
        type: "Feature", properties: { color, mode }, geometry: { type: "LineString", coordinates },
      })),
    }));
  },
  focus({ id, name, latitude, longitude }: { id: string; name: string; latitude: number; longitude: number }) {
    setColumnCollapsed("side", false);
    map.resize();
    map.flyTo({ center: [longitude, latitude], zoom: SCHOOL_FOCUS_ZOOM });
    const group = catalogGroups.find(({ items }) => items.some((school) => school.id === id));
    openSchoolPopup(group ? group.items : [{ id, name, detail: "" }], [longitude, latitude], Boolean(group));
  },
  fit(points: Point[]) {
    const valid = points.filter(validPoint);
    if (!valid.length) return;
    const bounds = valid.reduce((box, p) => box.extend([p.longitude, p.latitude]),
      new maplibregl.LngLatBounds([valid[0].longitude, valid[0].latitude], [valid[0].longitude, valid[0].latitude]));
    map.fitBounds(bounds, { padding: 50, maxZoom: 15 });
  },
};

// The map is secondary on a desktop; it can be enlarged to fill the window.
const mapToggle = byId<HTMLButtonElement>("map-toggle");
mapToggle.addEventListener("click", () => {
  const popupToRefresh = schoolPopup?.isOpen() ? activeSchoolPopup : null;
  const expanded = document.body.classList.toggle("map-expanded");
  mapToggle.textContent = expanded ? "Zmniejsz mapę" : "Powiększ mapę";
  mapToggle.setAttribute("aria-pressed", String(expanded));
  map.resize();
  if (popupToRefresh) openSchoolPopup(popupToRefresh.schools, popupToRefresh.coordinates, popupToRefresh.followsCatalog);
});
document.addEventListener("keydown", (event) => {
  if (event.key === "Escape" && document.body.classList.contains("map-expanded")) mapToggle.click();
});

const layout = document.querySelector<HTMLElement>("main.layout");
if (layout) setupColumns(layout);

void setupClassesView({
  origin: () => origin,
  arrival: arrivalTime,
  graphRevision: () => graphRevision,
  map: schoolMap,
});
