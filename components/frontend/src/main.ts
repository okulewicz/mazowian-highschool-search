import maplibregl from "maplibre-gl";
import { Protocol } from "pmtiles";
import { parseResponse, routeQuery, validPoint, type Mode, type Point } from "./route";
import { scheduleSummary } from "./sources";
import "./style.css";

const byId = <T extends HTMLElement>(id: string): T => {
  const element = document.getElementById(id);
  if (!element) throw new Error(`Missing element: ${id}`);
  return element as T;
};
const input = (id: string) => byId<HTMLInputElement>(id);
const status = byId<HTMLElement>("status");
const legs = byId<HTMLOListElement>("legs");
const mode = byId<HTMLSelectElement>("mode");
const departure = input("departure");
let scheduleSources: Record<string, unknown>[] | undefined;
const now = new Date();
departure.value = new Date(now.getTime() - now.getTimezoneOffset() * 60000).toISOString().slice(0, 16);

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
    output.textContent = sources.map((fields) =>
      ["id", "attribution", "source_url", "retrieved_at", "license", "service_valid_from", "service_valid_to", "feed_attributions"]
        .flatMap((key) => typeof fields[key] === "string" ? [`${key}: ${fields[key]}`] : [])
        .join("\n")
    ).join("\n\n");
    validity.textContent = scheduleSummary(sources, departure.value.slice(0, 10));
  } catch (error) {
    output.textContent = `Nie można wczytać informacji o źródłach: ${error instanceof Error ? error.message : "błąd"}`;
    validity.textContent = "Nie można sprawdzić ważności rozkładów.";
  }
}
void showSources();

maplibregl.addProtocol("pmtiles", new Protocol().tile);
const map = new maplibregl.Map({
  container: "map",
  center: [21.0122, 52.2297],
  zoom: 9,
  style: {
    version: 8,
    sources: {
      local: {
        type: "vector",
        url: `pmtiles://${window.location.origin}/tiles/map.pmtiles`,
        attribution: '© <a href="https://www.openstreetmap.org/copyright">OpenStreetMap contributors</a>; Geofabrik GmbH',
      },
    },
    layers: [
      { id: "background", type: "background", paint: { "background-color": "#f0eee7" } },
      { id: "landuse", type: "fill", source: "local", "source-layer": "landuse", paint: { "fill-color": "#dce9d5", "fill-opacity": 0.6 } },
      { id: "water", type: "fill", source: "local", "source-layer": "water", paint: { "fill-color": "#a7cfdf" } },
      { id: "waterway", type: "line", source: "local", "source-layer": "waterway", paint: { "line-color": "#a7cfdf", "line-width": 1 } },
      { id: "roads", type: "line", source: "local", "source-layer": "transportation", paint: { "line-color": "#aeb7b5", "line-width": ["interpolate", ["linear"], ["zoom"], 7, 0.4, 14, 2] } },
      { id: "buildings", type: "fill", source: "local", "source-layer": "building", paint: { "fill-color": "#d3d0c8" } },
    ],
  },
});
map.addControl(new maplibregl.NavigationControl(), "top-right");
map.on("error", () => { status.textContent = "Nie można wczytać lokalnej mapy. Sprawdź, czy wygenerowano kafelki."; });

let markers: maplibregl.Marker[] = [];
let currentRequest: AbortController | undefined;
let requestVersion = 0;

function invalidateRoute() {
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

map.on("click", (event) => {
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
for (const element of [mode, departure]) {
  element.addEventListener("change", invalidateRoute);
}
departure.addEventListener("change", () => {
  if (scheduleSources) byId<HTMLElement>("schedule-validity").textContent = scheduleSummary(scheduleSources, departure.value.slice(0, 10));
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
    const date = new Date(departure.value);
    if (Number.isNaN(date.getTime())) throw new Error("Sprawdź datę wyjazdu.");
    const query = routeQuery(point("from"), point("to"), date.toISOString(), mode.value as Mode);
    status.textContent = "Szukam trasy…";
    const response = await fetch("/otp/gtfs/v1", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ query }),
      signal: controller.signal,
    });
    if (!response.ok) throw new Error(`Serwer tras jest niedostępny (HTTP ${response.status}).`);
    const result = parseResponse(await response.json(), mode.value as Mode, date.toISOString());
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
