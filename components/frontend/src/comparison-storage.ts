const DATABASE_NAME = "mazowian-highschool";
const DATABASE_VERSION = 1;
const STORE_NAME = "comparison";
const SELECTION_KEY = "selected-classes";

let databasePromise: Promise<IDBDatabase> | undefined;

function openDatabase(): Promise<IDBDatabase> {
  if (typeof indexedDB === "undefined") return Promise.reject(new Error("Ta przeglądarka nie obsługuje IndexedDB."));
  if (databasePromise) return databasePromise;

  const pending = new Promise<IDBDatabase>((resolve, reject) => {
    const request = indexedDB.open(DATABASE_NAME, DATABASE_VERSION);
    request.onupgradeneeded = () => {
      if (!request.result.objectStoreNames.contains(STORE_NAME)) request.result.createObjectStore(STORE_NAME);
    };
    request.onerror = () => reject(request.error ?? new Error("Nie można otworzyć bazy przeglądarki."));
    request.onsuccess = () => {
      const database = request.result;
      database.onversionchange = () => {
        database.close();
        databasePromise = undefined;
      };
      resolve(database);
    };
  });
  const opening = pending.catch((error: unknown) => {
    databasePromise = undefined;
    throw error;
  });
  databasePromise = opening;
  return opening;
}

function isComparisonKey(value: unknown): value is string {
  if (typeof value !== "string") return false;
  try {
    const parsed: unknown = JSON.parse(value);
    return Array.isArray(parsed) && parsed.length === 2 &&
      parsed.every((part) => typeof part === "string" && part.length > 0) &&
      JSON.stringify(parsed) === value;
  } catch {
    return false;
  }
}

export async function loadComparedSelection(): Promise<string[]> {
  const database = await openDatabase();
  return new Promise((resolve, reject) => {
    const transaction = database.transaction(STORE_NAME, "readonly");
    const request = transaction.objectStore(STORE_NAME).get(SELECTION_KEY);
    let result: string[] = [];
    request.onsuccess = () => {
      const value: unknown = request.result;
      if (value === undefined) {
        result = [];
      } else if (Array.isArray(value) && value.every(isComparisonKey)) {
        result = [...new Set(value)];
      } else {
        reject(new Error("Zapisane porównanie ma nieprawidłowy format."));
      }
    };
    request.onerror = () => reject(request.error ?? new Error("Nie można odczytać zapisanego porównania."));
    transaction.oncomplete = () => resolve(result);
    transaction.onabort = () => reject(transaction.error ?? new Error("Odczyt zapisanego porównania został przerwany."));
    transaction.onerror = () => reject(transaction.error ?? new Error("Nie można odczytać zapisanego porównania."));
  });
}

export async function saveComparedSelection(keys: string[]): Promise<void> {
  if (!keys.every(isComparisonKey)) throw new Error("Nie można zapisać porównania z nieprawidłowymi identyfikatorami.");
  const database = await openDatabase();
  return new Promise((resolve, reject) => {
    const transaction = database.transaction(STORE_NAME, "readwrite");
    transaction.objectStore(STORE_NAME).put([...new Set(keys)], SELECTION_KEY);
    transaction.oncomplete = () => resolve();
    transaction.onabort = () => reject(transaction.error ?? new Error("Zapis porównania został przerwany."));
    transaction.onerror = () => reject(transaction.error ?? new Error("Nie można zapisać porównania."));
  });
}
