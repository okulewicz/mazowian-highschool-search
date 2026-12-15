import { validPoint, type Point } from "./route";
import type { Travel } from "./school-classes";

type SuccessfulTravel = Extract<Travel, { minutes: number }>;
export type CachedRoute = { travel: SuccessfulTravel; coordinates: [number, number][] };
export type CacheKey = {
  graph: string; origin: Point; arrival: string; schoolId: string; destination: Point; mode: "transit" | "bike";
};

const DATABASE = "mazowian-school-routes";
const STORE = "routes";
let databasePromise: Promise<IDBDatabase> | undefined;

function openDatabase(): Promise<IDBDatabase> {
  if (typeof indexedDB === "undefined") return Promise.reject(new Error("Ta przeglądarka nie obsługuje IndexedDB."));
  if (databasePromise) return databasePromise;
  const pending = new Promise<IDBDatabase>((resolve, reject) => {
    const request = indexedDB.open(DATABASE, 1);
    request.onupgradeneeded = () => request.result.createObjectStore(STORE);
    request.onerror = () => reject(request.error ?? new Error("Nie można otworzyć pamięci tras."));
    request.onsuccess = () => {
      request.result.onversionchange = () => { request.result.close(); databasePromise = undefined; };
      resolve(request.result);
    };
  });
  databasePromise = pending.catch((error: unknown) => { databasePromise = undefined; throw error; });
  return databasePromise;
}

function keyFor(key: CacheKey): string {
  if (!/^[0-9a-f]{64}$/.test(key.graph) || !key.schoolId || !validPoint(key.origin) ||
      !validPoint(key.destination) || !Number.isFinite(Date.parse(key.arrival))) {
    throw new Error("Nieprawidłowy klucz zapisanej trasy.");
  }
  return JSON.stringify([1, key.graph, key.origin.latitude, key.origin.longitude, key.arrival,
    key.schoolId, key.destination.latitude, key.destination.longitude, key.mode]);
}

function isCachedRoute(value: unknown): value is CachedRoute {
  if (!value || typeof value !== "object" || Array.isArray(value)) return false;
  const item = value as Record<string, unknown>;
  if (!item.travel || typeof item.travel !== "object" || Array.isArray(item.travel) || !Array.isArray(item.coordinates)) return false;
  const travel = item.travel as Record<string, unknown>;
  return typeof travel.minutes === "number" && Number.isFinite(travel.minutes) && travel.minutes >= 0 &&
    (travel.onFootOnly === undefined || typeof travel.onFootOnly === "boolean") &&
    ["transfers", "walkMinutes", "waitMinutes"].every((key) => travel[key] === undefined || travel[key] === null ||
      (typeof travel[key] === "number" && Number.isFinite(travel[key]) && travel[key] >= 0)) &&
    item.coordinates.every((point: unknown) => Array.isArray(point) && point.length === 2 &&
      validPoint({ longitude: point[0], latitude: point[1] }));
}

export async function loadCachedRoutes(keys: CacheKey[]): Promise<Map<string, CachedRoute>> {
  const database = await openDatabase();
  return new Promise((resolve, reject) => {
    const transaction = database.transaction(STORE, "readonly");
    const result = new Map<string, CachedRoute>();
    for (const key of keys) {
      const request = transaction.objectStore(STORE).get(keyFor(key));
      request.onsuccess = () => {
        if (request.result === undefined) return;
        if (!isCachedRoute(request.result)) {
          transaction.abort();
          reject(new Error("Zapisana trasa ma nieprawidłowy format."));
          return;
        }
        result.set(keyFor(key), request.result);
      };
    }
    transaction.oncomplete = () => resolve(result);
    transaction.onabort = () => reject(transaction.error ?? new Error("Odczyt pamięci tras został przerwany."));
    transaction.onerror = () => reject(transaction.error ?? new Error("Nie można odczytać pamięci tras."));
  });
}

export async function saveCachedRoute(key: CacheKey, route: CachedRoute): Promise<void> {
  if (!isCachedRoute(route)) throw new Error("Nie można zapisać nieprawidłowej trasy.");
  const database = await openDatabase();
  return new Promise((resolve, reject) => {
    const transaction = database.transaction(STORE, "readwrite");
    transaction.objectStore(STORE).put(route, keyFor(key));
    transaction.oncomplete = () => resolve();
    transaction.onabort = () => reject(transaction.error ?? new Error("Zapis trasy został przerwany."));
    transaction.onerror = () => reject(transaction.error ?? new Error("Nie można zapisać trasy."));
  });
}

export function cachedRouteKey(key: CacheKey): string {
  return keyFor(key);
}
