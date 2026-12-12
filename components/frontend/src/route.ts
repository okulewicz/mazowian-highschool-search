export type Point = { latitude: number; longitude: number };
export type Mode = "transit" | "walk" | "bike";
export type Leg = {
  mode: string;
  from: string;
  to: string;
  route: string | null;
  transit: boolean;
  geometry: [number, number][];
};
export type Itinerary = { start: string; end: string; legs: Leg[] };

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

export function routeQuery(from: Point, to: Point, departure: string, mode: Mode): string {
  if (!validPoint(from) || !validPoint(to) || Number.isNaN(Date.parse(departure))) {
    throw new Error("Sprawdź współrzędne i datę wyjazdu.");
  }
  const modes = mode === "transit"
    ? "direct: [WALK]"
    : `direct: [${mode === "bike" ? "BICYCLE" : "WALK"}], directOnly: true`;
  return `{
    planConnection(
      origin: { location: { coordinate: { latitude: ${from.latitude}, longitude: ${from.longitude} } } }
      destination: { location: { coordinate: { latitude: ${to.latitude}, longitude: ${to.longitude} } } }
      dateTime: { earliestDeparture: ${JSON.stringify(departure)} }
      modes: { ${modes} }
    ) {
      edges { node { start end legs { mode from { name } to { name } route { shortName } legGeometry { points } } } }
    }
  }`;
}

function object(value: unknown): Record<string, unknown> {
  if (!value || typeof value !== "object" || Array.isArray(value)) {
    throw new Error("Serwer zwrócił nieprawidłową odpowiedź.");
  }
  return value as Record<string, unknown>;
}

export function parseResponse(value: unknown, preferredMode?: Mode): Itinerary | null {
  const response = object(value);
  if (Array.isArray(response.errors) && response.errors.length) {
    throw new Error("Serwer nie mógł wyznaczyć trasy.");
  }
  const connection = object(object(response.data).planConnection);
  if (!Array.isArray(connection.edges)) throw new Error("Serwer zwrócił nieprawidłową trasę.");
  if (!connection.edges.length) return null;
  const edge = preferredMode === "transit"
    ? connection.edges.find((item) => {
      const legs = object(object(item).node).legs;
      return Array.isArray(legs) && legs.some((leg) => object(leg).route != null);
    }) ?? connection.edges[0]
    : connection.edges[0];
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
      geometry: geometry ? decodePolyline(geometry) : [] };
  });
  return { start: node.start, end: node.end, legs };
}
