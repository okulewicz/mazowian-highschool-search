type Position = [number, number];

const isPosition = (value: unknown): value is Position =>
  Array.isArray(value) && value.length === 2 && value.every((n) => typeof n === "number" && Number.isFinite(n));

// Convex hull of the WTP stops, published by transport-data in the manifest; null when absent or malformed.
export function wtpCoverageRing(sources: unknown, id = "warsaw"): Position[] | null {
  if (!Array.isArray(sources)) return null;
  const source = sources.find((item) => item && typeof item === "object" && (item as { id?: unknown }).id === id);
  const ring: unknown = source && (source as { coverage_hull?: unknown }).coverage_hull;
  if (!Array.isArray(ring) || ring.length < 4 || !ring.every(isPosition)) return null;
  const [first, last] = [ring[0], ring[ring.length - 1]];
  return first[0] === last[0] && first[1] === last[1] ? ring : null;
}

// Outline of the powiaty with downloaded school data (administrative-boundaries); null when malformed.
export function schoolCoverageLines(collection: unknown): Position[][] | null {
  const geometry = (collection as { features?: { geometry?: { type?: unknown; coordinates?: unknown } }[] } | null)
    ?.features?.[0]?.geometry;
  if (geometry?.type !== "MultiLineString" || !Array.isArray(geometry.coordinates)) return null;
  const lines = geometry.coordinates;
  if (!lines.length || !lines.every((line) => Array.isArray(line) && line.length >= 2 && line.every(isPosition))) return null;
  return lines as Position[][];
}

export function schoolCoverageSource(collection: unknown): { attribution: string; retrievedAt: string } | null {
  const source = (collection as { source?: { attribution?: unknown; retrieved_at?: unknown } } | null)?.source;
  return typeof source?.attribution === "string" && typeof source.retrieved_at === "string"
    ? { attribution: source.attribution, retrievedAt: source.retrieved_at } : null;
}
