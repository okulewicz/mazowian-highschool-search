export type Candidate = { label: string; latitude: number; longitude: number };
export type SearchResult =
  | { kind: "ok"; items: Candidate[] }
  | { kind: "unavailable" }
  | { kind: "error" };

export const MIN_QUERY_LENGTH = 3;
export const MAX_QUERY_LENGTH = 200;
export const RESULT_LIMIT = 5;

// Photon accepts `lon`/`lat` as a ranking bias; this is the centre of Mazovia, not the user's location.
const BIAS = { lat: "52.23", lon: "21.01" };

export function normalizeQuery(text: string): string {
  return text.trim().replace(/\s+/g, " ").slice(0, MAX_QUERY_LENGTH);
}

export function searchUrl(query: string): string {
  const params = new URLSearchParams({
    q: query, limit: String(RESULT_LIMIT), lang: "default", lat: BIAS.lat, lon: BIAS.lon,
  });
  return `/geocode/?${params}`;
}

const text = (value: unknown): string => (typeof value === "string" ? value.trim() : "");

function label(properties: Record<string, unknown>): string {
  const street = [text(properties.street), text(properties.housenumber)].filter(Boolean).join(" ");
  const place = [text(properties.postcode), text(properties.city) || text(properties.district)]
    .filter(Boolean).join(" ");
  const parts = [text(properties.name), street, place, text(properties.county)].filter(Boolean);
  return parts.filter((part, index) => parts.indexOf(part) === index).join(", ");
}

// Photon GeoJSON FeatureCollection; invalid features are dropped rather than trusted.
export function parseFeatures(body: unknown): Candidate[] {
  if (!body || typeof body !== "object" || !("features" in body) || !Array.isArray(body.features)) {
    throw new Error("Invalid geocoder response");
  }
  const items: Candidate[] = [];
  for (const feature of body.features as unknown[]) {
    if (!feature || typeof feature !== "object") continue;
    const { geometry, properties } = feature as { geometry?: unknown; properties?: unknown };
    if (!geometry || typeof geometry !== "object" || (geometry as { type?: unknown }).type !== "Point") continue;
    const coordinates = (geometry as { coordinates?: unknown }).coordinates;
    if (!Array.isArray(coordinates) || coordinates.length < 2) continue;
    const [longitude, latitude] = coordinates;
    if (typeof longitude !== "number" || typeof latitude !== "number" ||
        !Number.isFinite(longitude) || !Number.isFinite(latitude) ||
        Math.abs(latitude) > 90 || Math.abs(longitude) > 180) continue;
    const name = label(properties && typeof properties === "object" ? properties as Record<string, unknown> : {});
    items.push({ label: name || `${latitude.toFixed(5)}, ${longitude.toFixed(5)}`, latitude, longitude });
    if (items.length === RESULT_LIMIT) break;
  }
  return items;
}

export async function searchAddress(
  query: string, signal: AbortSignal, fetchImpl: typeof fetch = fetch,
): Promise<SearchResult> {
  let response: Response;
  try {
    response = await fetchImpl(searchUrl(query), { signal, cache: "no-store", credentials: "omit" });
  } catch (error) {
    if (signal.aborted) throw error;
    return { kind: "unavailable" };
  }
  if ([404, 502, 503, 504].includes(response.status)) return { kind: "unavailable" };
  if (!response.ok) return { kind: "error" };
  try {
    return { kind: "ok", items: parseFeatures(await response.json()) };
  } catch (error) {
    if (signal.aborted) throw error;
    return { kind: "error" };
  }
}
