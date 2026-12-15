import maplibregl from "maplibre-gl";
import { Protocol } from "pmtiles";
import { arrivalTimestamp, parseResponse, routeQuery, validPoint, type Mode, type Point } from "./route";
import { oldestTuesdayForWtp, scheduleSummary } from "./sources";
import { MIN_QUERY_LENGTH, normalizeQuery, searchAddress, type Candidate } from "./geocode";
import { mapStyle } from "./map-style";
import { setupClassesView } from "./classes-view";
import { loadSchoolManifest, renderProvenance } from "./provenance-view";
import "./style.css";

const byId = <T extends HTMLElement>(id: string): T => {
  const element = document.getElementById(id);
  if (!element) throw new Error(`Missing element: ${id}`);
  return element as T;
};
const input = (id: string) => byId<HTMLInputElement>(id);
const status = byId<HTMLElement>("status");
const mapStatus = byId<HTMLElement>("map-status");
const legs = byId<HTMLOListElement>("legs");
const mode = byId<HTMLSelectElement>("mode");
const arrival = input("arrival");
const arrivalDateNote = byId<HTMLElement>("arrival-date-note");
let scheduleSources: Record<string, unknown>[] | undefined;
let transportManifest: unknown = null;
let travelDate: string | null = null;
arrival.value = "07:50";
const arrivalTime = () => travelDate && arrival.value ? arrivalTimestamp(travelDate, arrival.value) : null;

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
    arrivalDateNote.textContent = "Nie można ustalić daty: manifest rozkładów WTP jest niedostępny. Sprawdź lokalne dane i konfigurację z WTP (np. docker-compose.wtp.yml).";
    output.textContent = `Nie można wczytać informacji o źródłach: ${error instanceof Error ? error.message : "błąd"}`;
    validity.textContent = "Nie można sprawdzić ważności rozkładów.";
  }
  document.dispatchEvent(new Event("route-inputs-changed"));
}
void showSources().then(async () => renderProvenance(await loadSchoolManifest(), transportManifest));

const tileUrl = fetch("/tiles/manifest.json", { cache: "no-cache" })
  .then(async (response) => {
    if (!response.ok) throw new Error("Tile manifest unavailable");
    const manifest: unknown = await response.json();
    if (!manifest || typeof manifest !== "object" || !("schema_version" in manifest) ||
        manifest.schema_version !== 1 || !("version" in manifest) ||
        typeof manifest.version !== "string" || !/^[0-9a-f]{64}$/.test(manifest.version) ||
        !("tiles_sha256" in manifest) || typeof manifest.tiles_sha256 !== "string" ||
        !/^[0-9a-f]{64}$/.test(manifest.tiles_sha256)) {
      throw new Error("Invalid tile version");
    }
    return `/tiles/versions/${manifest.version}/map.pmtiles?sha256=${manifest.tiles_sha256}`;
  })
  .catch(() => {
    mapStatus.textContent = "Nie można sprawdzić wersji mapy; używam bieżących kafelków bez trwałego cache.";
    return "/tiles/map.pmtiles";
  });
const protocol = new Protocol();
maplibregl.addProtocol("pmtiles", async (params, controller) =>
  protocol.tile({ ...params, url: params.url.replace("/tiles/map.pmtiles", await tileUrl) }, controller)
);
const map = new maplibregl.Map({
  container: "map",
  center: [21.0122, 52.2297],
  zoom: 9,
  style: mapStyle(`pmtiles://${window.location.origin}/tiles/map.pmtiles`),
});
map.addControl(new maplibregl.NavigationControl(), "top-right");
map.on("error", () => { mapStatus.textContent = "Nie można wczytać lokalnej mapy. Sprawdź, czy wygenerowano kafelki."; });

let markers: maplibregl.Marker[] = [];
let currentRequest: AbortController | undefined;
let requestVersion = 0;

function invalidateRoute() {
  queueMicrotask(() => document.dispatchEvent(new Event("route-inputs-changed")));
  requestVersion++;
  currentRequest?.abort();
  legs.replaceChildren();
  if (map.getLayer("route")) map.removeLayer("route");
  if (map.getSource("route")) map.removeSource("route");
}

function point(prefix: string): Point {
  const lat = input(`${prefix}-lat`), lon = input(`${prefix}-lon`);
  return {
    latitude: lat.value.trim() ? Number(lat.value) : NaN,
    longitude: lon.value.trim() ? Number(lon.value) : NaN,
  };
}

function setPoint(prefix: string, value: Point) {
  input(`${prefix}-lat`).value = value.latitude.toFixed(6);
  input(`${prefix}-lon`).value = value.longitude.toFixed(6);
}

function updateMarkers() {
  markers.forEach((marker) => marker.remove());
  markers = [];
  for (const [prefix, label] of [["from", "A"], ["to", "B"]] as const) {
    const position = point(prefix);
    if (!validPoint(position)) continue;
    const element = document.createElement("div");
    element.className = "marker";
    element.textContent = label;
    markers.push(new maplibregl.Marker({ element }).setLngLat([position.longitude, position.latitude]).addTo(map));
  }
}

// Each point has its own search box; Photon matches addresses and named places (POI) alike.
function setupSearch(prefix: "from" | "to", name: "A" | "B") {
  const query = input(`${prefix}-query`);
  const statusLine = byId<HTMLElement>(`${prefix}-status`);
  const results = byId<HTMLUListElement>(`${prefix}-results`);
  let timer: ReturnType<typeof setTimeout> | undefined;
  let request: AbortController | undefined;

  function choose(candidate: Candidate) {
    invalidateRoute();
    setPoint(prefix, candidate);
    updateMarkers();
    map.flyTo({ center: [candidate.longitude, candidate.latitude], zoom: Math.max(map.getZoom(), 14) });
    results.replaceChildren();
    statusLine.textContent = `Ustawiono punkt ${name}: ${candidate.label}.`;
    const other = prefix === "from" ? "to" : "from";
    status.textContent = validPoint(point(other)) ? "Punkty wybrane. Wyznacz trasę."
      : `Wybierz punkt ${prefix === "from" ? "B" : "A"}.`;
  }

  async function search() {
    request?.abort();
    results.replaceChildren();
    const text = normalizeQuery(query.value);
    if (text.length < MIN_QUERY_LENGTH) {
      statusLine.textContent = text ? `Wpisz co najmniej ${MIN_QUERY_LENGTH} znaki albo podaj współrzędne ręcznie.` : "";
      return;
    }
    const controller = new AbortController();
    request = controller;
    statusLine.textContent = "Szukam…";
    try {
      const result = await searchAddress(text, controller.signal);
      if (controller.signal.aborted) return;
      if (result.kind === "unavailable") {
        statusLine.textContent = "Wyszukiwanie adresów i miejsc jest niedostępne. Podaj współrzędne ręcznie lub wskaż punkt na mapie.";
      } else if (result.kind === "error") {
        statusLine.textContent = "Nie udało się wyszukać. Spróbuj ponownie albo podaj współrzędne ręcznie.";
      } else if (result.items.length === 0) {
        statusLine.textContent = "Nie znaleziono adresu ani miejsca. Sprawdź pisownię albo podaj współrzędne ręcznie.";
      } else {
        statusLine.textContent = result.items.length === 1
          ? `Znaleziono 1 wynik. Potwierdź go, aby ustawić punkt ${name}.`
          : `Znaleziono ${result.items.length} wyników. Wybierz właściwy, aby ustawić punkt ${name}.`;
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
    } catch {
      // Aborted by a newer search.
    }
  }

  byId<HTMLFormElement>(`${prefix}-search`).addEventListener("submit", (event) => {
    event.preventDefault();
    clearTimeout(timer);
    void search();
  });
  query.addEventListener("input", () => {
    clearTimeout(timer);
    request?.abort();
    results.replaceChildren();
    statusLine.textContent = "";
    timer = setTimeout(() => void search(), 500);
  });
}

setupSearch("from", "A");
setupSearch("to", "B");

map.on("click", (event) => {
  // A click on a catalog school opens its popup and must not move the route points.
  if (map.getLayer("catalog") && map.queryRenderedFeatures(event.point, { layers: ["catalog"] }).length) return;
  const prefix = validPoint(point("from")) && !validPoint(point("to")) ? "to" : "from";
  if (prefix === "from") {
    input("to-lat").value = "";
    input("to-lon").value = "";
  }
  invalidateRoute();
  setPoint(prefix, { latitude: event.lngLat.lat, longitude: event.lngLat.lng });
  updateMarkers();
  status.textContent = prefix === "from" ? "Wybierz punkt B." : "Punkty wybrane. Wyznacz trasę.";
});
for (const id of ["from-lat", "from-lon", "to-lat", "to-lon"]) {
  input(id).addEventListener("input", () => { invalidateRoute(); updateMarkers(); });
}
for (const element of [mode, arrival]) {
  element.addEventListener("change", invalidateRoute);
}
arrival.addEventListener("change", () => {
  if (scheduleSources) byId<HTMLElement>("schedule-validity").textContent = scheduleSummary(scheduleSources, travelDate ?? "");
});
byId<HTMLButtonElement>("clear").addEventListener("click", () => {
  invalidateRoute();
  for (const id of ["from-lat", "from-lon", "to-lat", "to-lon"]) input(id).value = "";
  updateMarkers();
  status.textContent = "Wybierz punkt A.";
});

byId<HTMLFormElement>("route-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  invalidateRoute();
  const version = requestVersion;
  const controller = new AbortController();
  currentRequest = controller;
  try {
    const time = arrivalTime();
    if (!time) throw new Error("Nie można ustalić daty przyjazdu z dostępnego rozkładu WTP.");
    const query = routeQuery(point("from"), point("to"), time, mode.value as Mode);
    status.textContent = "Szukam trasy…";
    const response = await fetch("/otp/gtfs/v1", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ query }),
      signal: controller.signal,
    });
    if (!response.ok) throw new Error(`Serwer tras jest niedostępny (HTTP ${response.status}).`);
    const result = parseResponse(await response.json(), mode.value as Mode, time);
    if (version !== requestVersion) return;
    if (!result) { status.textContent = "Nie znaleziono trasy."; return; }
    const minutes = Math.round((Date.parse(result.end) - Date.parse(result.start)) / 60000);
    status.textContent = mode.value === "transit" && !result.legs.some((leg) => leg.transit)
      ? `Nie znaleziono połączenia komunikacją; pokazuję trasę pieszą. Czas podróży: ${minutes} min.`
      : `Czas podróży: ${minutes} min.`;
    const coordinates = result.legs.flatMap((leg) => leg.geometry);
    for (const leg of result.legs) {
      const item = document.createElement("li");
      item.textContent = `${leg.mode}${leg.route ? ` ${leg.route}` : ""}: ${leg.from} → ${leg.to}`;
      legs.append(item);
    }
    if (coordinates.length >= 2 && map.isStyleLoaded()) {
      map.addSource("route", { type: "geojson", data: {
        type: "Feature", properties: {}, geometry: { type: "LineString", coordinates },
      } });
      map.addLayer({ id: "route", type: "line", source: "route", paint: { "line-color": "#d94827", "line-width": 5 } });
      const bounds = coordinates.reduce(
        (box, coordinate) => box.extend(coordinate), new maplibregl.LngLatBounds(coordinates[0], coordinates[0]),
      );
      map.fitBounds(bounds, { padding: 45 });
    }
  } catch (error) {
    if (version !== requestVersion || controller.signal.aborted) return;
    status.textContent = error instanceof Error ? error.message : "Nie udało się wyznaczyć trasy.";
  }
});

function setDestination(position: Point, label: string) {
  invalidateRoute();
  setPoint("to", position);
  updateMarkers();
  map.flyTo({ center: [position.longitude, position.latitude], zoom: Math.max(map.getZoom(), 14) });
  byId<HTMLElement>("to-status").textContent = `Ustawiono punkt B: ${label}.`;
  byId<HTMLElement>("to-results").replaceChildren();
  status.textContent = validPoint(point("from")) ? "Punkty wybrane. Wyznacz trasę." : "Wybierz punkt A.";
}

// Map layers driven by the school list: catalog schools, numbered compared schools and their routes.
const whenStyle = (action: () => void) => (map.isStyleLoaded() ? action() : map.once("load", action));
const emptyCollection = (): GeoJSON.FeatureCollection => ({ type: "FeatureCollection", features: [] });
let catalogClick: ((id: string) => void) | undefined;
whenStyle(() => {
  map.addSource("catalog", { type: "geojson", data: emptyCollection() });
  map.addLayer({ id: "catalog", type: "circle", source: "catalog", paint: {
    "circle-radius": ["interpolate", ["linear"], ["zoom"], 9, 4, 14, 8],
    "circle-color": "#6a2c91", "circle-stroke-color": "#ffffff", "circle-stroke-width": 1.5,
  } });
  map.addSource("compare-routes", { type: "geojson", data: emptyCollection() });
  map.addLayer({ id: "compare-routes", type: "line", source: "compare-routes",
    paint: { "line-color": ["get", "color"], "line-width": 4, "line-opacity": 0.85 } });
  map.on("click", "catalog", (event) => {
    const feature = event.features?.[0];
    const id = feature?.properties?.id;
    if (typeof id !== "string" || feature?.geometry.type !== "Point") return;
    const box = document.createElement("div");
    box.append(Object.assign(document.createElement("strong"), { textContent: String(feature.properties?.name ?? "") }));
    const detail = String(feature.properties?.detail ?? "");
    if (detail) box.append(Object.assign(document.createElement("p"), { textContent: detail }));
    const show = Object.assign(document.createElement("button"), { type: "button", textContent: "Pokaż w tabeli", className: "secondary" });
    show.addEventListener("click", () => catalogClick?.(id));
    box.append(show);
    new maplibregl.Popup({ maxWidth: "280px" }).setLngLat(feature.geometry.coordinates as [number, number]).setDOMContent(box).addTo(map);
  });
  map.on("mouseenter", "catalog", () => { map.getCanvas().style.cursor = "pointer"; });
  map.on("mouseleave", "catalog", () => { map.getCanvas().style.cursor = ""; });
});

let comparedMarkers: maplibregl.Marker[] = [];
const schoolMap = {
  setCatalog(points: { id: string; name: string; detail: string; latitude: number; longitude: number }[]) {
    whenStyle(() => (map.getSource("catalog") as maplibregl.GeoJSONSource | undefined)?.setData({
      type: "FeatureCollection",
      features: points.map(({ id, name, detail, latitude, longitude }) => ({
        type: "Feature", properties: { id, name, detail }, geometry: { type: "Point", coordinates: [longitude, latitude] },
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
  setRoutes(lines: { color: string; coordinates: [number, number][] }[]) {
    whenStyle(() => (map.getSource("compare-routes") as maplibregl.GeoJSONSource | undefined)?.setData({
      type: "FeatureCollection",
      features: lines.filter((line) => line.coordinates.length >= 2).map(({ color, coordinates }) => ({
        type: "Feature", properties: { color }, geometry: { type: "LineString", coordinates },
      })),
    }));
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
  const expanded = document.body.classList.toggle("map-expanded");
  mapToggle.textContent = expanded ? "Zmniejsz mapę" : "Powiększ mapę";
  mapToggle.setAttribute("aria-pressed", String(expanded));
  map.resize();
});
document.addEventListener("keydown", (event) => {
  if (event.key === "Escape" && document.body.classList.contains("map-expanded")) mapToggle.click();
});

void setupClassesView({
  setDestination,
  origin: () => point("from"),
  arrival: arrivalTime,
  mode: () => mode.value as Mode,
  map: schoolMap,
});
