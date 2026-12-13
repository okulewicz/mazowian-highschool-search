import maplibregl from "maplibre-gl";
import { Protocol } from "pmtiles";
import { parseResponse, routeQuery, validPoint, type Mode, type Point } from "./route";
import { scheduleSummary } from "./sources";
import { MIN_QUERY_LENGTH, normalizeQuery, searchAddress, type Candidate } from "./geocode";
import { mapStyle } from "./map-style";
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

const addressQuery = input("address-query");
const addressStatus = byId<HTMLElement>("address-status");
const addressResults = byId<HTMLUListElement>("address-results");
let addressTimer: ReturnType<typeof setTimeout> | undefined;
let addressRequest: AbortController | undefined;

function chooseHome(candidate: Candidate) {
  invalidateRoute();
  setPoint("from", candidate);
  updateMarkers();
  map.flyTo({ center: [candidate.longitude, candidate.latitude], zoom: Math.max(map.getZoom(), 14) });
  addressResults.replaceChildren();
  addressStatus.textContent = `Ustawiono punkt A: ${candidate.label}.`;
  status.textContent = validPoint(point("to")) ? "Punkty wybrane. Wyznacz trasę." : "Wybierz punkt B.";
}

async function searchHome() {
  addressRequest?.abort();
  addressResults.replaceChildren();
  const query = normalizeQuery(addressQuery.value);
  if (query.length < MIN_QUERY_LENGTH) {
    addressStatus.textContent = query ? `Wpisz co najmniej ${MIN_QUERY_LENGTH} znaki albo podaj współrzędne ręcznie.` : "";
    return;
  }
  const controller = new AbortController();
  addressRequest = controller;
  addressStatus.textContent = "Szukam adresu…";
  try {
    const result = await searchAddress(query, controller.signal);
    if (controller.signal.aborted) return;
    if (result.kind === "unavailable") {
      addressStatus.textContent = "Wyszukiwanie adresów jest niedostępne. Podaj współrzędne ręcznie lub wskaż punkt na mapie.";
    } else if (result.kind === "error") {
      addressStatus.textContent = "Nie udało się wyszukać adresu. Spróbuj ponownie albo podaj współrzędne ręcznie.";
    } else if (result.items.length === 0) {
      addressStatus.textContent = "Nie znaleziono adresu. Sprawdź pisownię albo podaj współrzędne ręcznie.";
    } else {
      addressStatus.textContent = result.items.length === 1
        ? "Znaleziono 1 wynik. Potwierdź go, aby ustawić punkt A."
        : `Znaleziono ${result.items.length} wyników. Wybierz właściwy, aby ustawić punkt A.`;
      for (const candidate of result.items) {
        const item = document.createElement("li");
        const button = document.createElement("button");
        button.type = "button";
        button.textContent = candidate.label;
        button.addEventListener("click", () => chooseHome(candidate));
        item.append(button);
        addressResults.append(item);
      }
    }
  } catch {
    // Aborted by a newer search.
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

byId<HTMLFormElement>("address-form").addEventListener("submit", (event) => {
  event.preventDefault();
  clearTimeout(addressTimer);
  void searchHome();
});
addressQuery.addEventListener("input", () => {
  clearTimeout(addressTimer);
  addressRequest?.abort();
  addressResults.replaceChildren();
  addressStatus.textContent = "";
  addressTimer = setTimeout(() => void searchHome(), 500);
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
