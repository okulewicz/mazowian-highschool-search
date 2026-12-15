export type Point = { latitude: number; longitude: number };
export type Mode = "transit" | "walk" | "bike";
export type Leg = {
  mode: string;
  from: string;
  to: string;
  route: string | null;
  transit: boolean;
  // Leg duration in seconds when the server reports it.
  duration: number | null;
  geometry: [number, number][];
};
export type Itinerary = { start: string; end: string; legs: Leg[] };
export const TRANSFER_COST = 120;
export const TRANSFER_SLACK = "PT5M";

export function routeGeometryKey(schoolId: string, mode: Mode): string {
  return `${mode}:${schoolId}`;
}

export function cacheRouteGeometry(
  routes: Map<string, [number, number][]>,
  schoolId: string,
  mode: Mode,
  legs: Pick<Leg, "geometry">[],
): void {
  routes.set(routeGeometryKey(schoolId, mode), legs.flatMap((leg) => leg.geometry));
}

export function validPoint(point: Point): boolean {
  return Number.isFinite(point.latitude) && Math.abs(point.latitude) <= 90 &&
    Number.isFinite(point.longitude) && Math.abs(point.longitude) <= 180;
}

export function decodePolyline(encoded: string): [number, number][] {
  let index = 0, latitude = 0, longitude = 0;
  const points: [number, number][] = [];
  function number(): number {
    let result = 0, shift = 0, value: number;
    do {
      if (index >= encoded.length || shift > 30) throw new Error("Nieprawidłowa geometria trasy.");
      value = encoded.charCodeAt(index++) - 63;
      if (value < 0 || value > 63) throw new Error("Nieprawidłowa geometria trasy.");
      result |= (value & 31) << shift;
      shift += 5;
    } while (value >= 32);
    return (result & 1) ? ~(result >> 1) : result >> 1;
  }
  while (index < encoded.length) {
    latitude += number();
    longitude += number();
    points.push([longitude / 1e5, latitude / 1e5]);
  }
  return points;
}

export function arrivalTimestamp(date: string, time: string): string {
  const dateMatch = /^(\d{4})-(\d{2})-(\d{2})$/.exec(date);
  const timeMatch = /^([01]\d|2[0-3]):([0-5]\d)$/.exec(time);
  if (!dateMatch || !timeMatch) {
    throw new Error("Sprawdź datę i godzinę przyjazdu.");
  }
  const parsedDate = new Date(`${date}T00:00:00Z`);
  if (!Number.isFinite(parsedDate.getTime()) || parsedDate.toISOString().slice(0, 10) !== date) {
    throw new Error("Sprawdź datę i godzinę przyjazdu.");
  }
  const [, year, month, day] = dateMatch;
  const [, hour, minute] = timeMatch;
  const offsetText = new Intl.DateTimeFormat("en", {
    timeZone: "Europe/Warsaw",
    timeZoneName: "longOffset",
  }).formatToParts(new Date(Date.UTC(Number(year), Number(month) - 1, Number(day), 12)))
    .find((part) => part.type === "timeZoneName")?.value;
  const offsetMatch = offsetText === "GMT" ? null : /^GMT([+-])(\d{2}):(\d{2})$/.exec(offsetText ?? "");
  if (offsetText !== "GMT" && !offsetMatch) throw new Error("Nie można ustalić strefy czasowej Warszawy.");
  const offsetMinutes = offsetMatch
    ? (offsetMatch[1] === "+" ? 1 : -1) * (Number(offsetMatch[2]) * 60 + Number(offsetMatch[3]))
    : 0;
  return new Date(Date.UTC(Number(year), Number(month) - 1, Number(day), Number(hour), Number(minute)) -
    offsetMinutes * 60_000).toISOString();
}

export function routeQuery(from: Point, to: Point, arrival: string, mode: Mode): string {
  if (!validPoint(from) || !validPoint(to) || Number.isNaN(Date.parse(arrival))) {
    throw new Error("Sprawdź współrzędne i godzinę przyjazdu.");
  }
  const modes = mode === "transit"
    ? "direct: [WALK]"
    : `direct: [${mode === "bike" ? "BICYCLE" : "WALK"}], directOnly: true`;
  const preferences = mode === "transit"
    ? `preferences: { transit: { transfer: { cost: ${TRANSFER_COST}, slack: "${TRANSFER_SLACK}" } } }`
    : "";
  return `{
    planConnection(
      origin: { location: { coordinate: { latitude: ${from.latitude}, longitude: ${from.longitude} } } }
      destination: { location: { coordinate: { latitude: ${to.latitude}, longitude: ${to.longitude} } } }
      dateTime: { latestArrival: ${JSON.stringify(arrival)} }
      modes: { ${modes} }
      ${preferences}
    ) {
      edges { node { start end generalizedCost legs { mode duration from { name } to { name } route { shortName } legGeometry { points } } } }
    }
  }`;
}

function object(value: unknown): Record<string, unknown> {
  if (!value || typeof value !== "object" || Array.isArray(value)) {
    throw new Error("Serwer zwrócił nieprawidłową odpowiedź.");
  }
  return value as Record<string, unknown>;
}

export function parseResponse(value: unknown, preferredMode?: Mode, latestArrival?: string): Itinerary | null {
  const response = object(value);
  if (Array.isArray(response.errors) && response.errors.length) {
    throw new Error("Serwer nie mógł wyznaczyć trasy.");
  }
  const connection = object(object(response.data).planConnection);
  if (!Array.isArray(connection.edges)) throw new Error("Serwer zwrócił nieprawidłową trasę.");
  if (!connection.edges.length) return null;
  let edge = connection.edges[0];
  if (preferredMode === "transit") {
    let bestScore = Infinity;
    for (const candidate of connection.edges) {
      const node = object(object(candidate).node);
      if (!Array.isArray(node.legs)) throw new Error("Serwer zwrócił nieprawidłową trasę.");
      if (!node.legs.some((leg) => object(leg).route != null)) continue;
      const end = typeof node.end === "string" ? Date.parse(node.end) : NaN;
      const requested = latestArrival ? Date.parse(latestArrival) : NaN;
      if (!Number.isFinite(end) || !Number.isFinite(requested) ||
          typeof node.generalizedCost !== "number" || !Number.isFinite(node.generalizedCost) || node.generalizedCost <= 0) {
        throw new Error("Serwer zwrócił nieprawidłowy koszt trasy.");
      }
      const score = node.generalizedCost + Math.max(0, requested - end) / 1000;
      if (score < bestScore) { edge = candidate; bestScore = score; }
    }
  }
  const node = object(object(edge).node);
  if (typeof node.start !== "string" || typeof node.end !== "string" || !Array.isArray(node.legs)) {
    throw new Error("Serwer zwrócił nieprawidłową trasę.");
  }
  const legs = node.legs.map((item): Leg => {
    const leg = object(item);
    const from = object(leg.from), to = object(leg.to);
    if (typeof leg.mode !== "string" || typeof from.name !== "string" || typeof to.name !== "string") {
      throw new Error("Serwer zwrócił nieprawidłowy odcinek trasy.");
    }
    const geometry = leg.legGeometry == null ? null : object(leg.legGeometry).points;
    if (geometry != null && typeof geometry !== "string") throw new Error("Nieprawidłowa geometria trasy.");
    const route = leg.route == null ? null : object(leg.route).shortName;
    return { mode: leg.mode, from: from.name, to: to.name, transit: leg.route != null,
      route: typeof route === "string" ? route : null,
      duration: typeof leg.duration === "number" && Number.isFinite(leg.duration) && leg.duration >= 0 ? leg.duration : null,
      geometry: geometry ? decodePolyline(geometry) : [] };
  });
  return { start: node.start, end: node.end, legs };
}

// Transfers, walking and waiting of an itinerary (minutes). Only WALK legs count as walking (a bike leg is
// not walking); walking is null without walking legs or leg durations, waiting null without durations.
export function itineraryStats(itinerary: Itinerary): { transfers: number; walkMinutes: number | null; waitMinutes: number | null } {
  const rides = itinerary.legs.filter((leg) => leg.transit).length;
  const known = itinerary.legs.every((leg) => leg.duration !== null);
  const walking = itinerary.legs.filter((leg) => leg.mode === "WALK");
  const walk = walking.reduce((sum, leg) => sum + (leg.duration ?? 0), 0);
  const moving = itinerary.legs.reduce((sum, leg) => sum + (leg.duration ?? 0), 0);
  const total = (Date.parse(itinerary.end) - Date.parse(itinerary.start)) / 1000;
  return {
    transfers: Math.max(0, rides - 1),
    walkMinutes: known && walking.length ? Math.round(walk / 60) : null,
    waitMinutes: known && Number.isFinite(total) ? Math.max(0, Math.round((total - moving) / 60)) : null,
  };
}