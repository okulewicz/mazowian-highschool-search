// Provenance: what the project is, where each dataset comes from and under which terms.
// Pure functions over the published manifests (`/data/manifest.json`, `/sources/manifest.json`).
import { NO_THRESHOLD_TEXT, safeUrl } from "./school-classes.ts";

export const PROTOTYPE_NOTICE =
  "Projekt tworzony dla zabawy — prototyp, nie oficjalny serwis naboru. " +
  "Dane mogą być niekompletne lub nieaktualne; źródła w stopce.";
export const NO_DATA = "brak danych";
export const OSM_ATTRIBUTION = "© OpenStreetMap contributors (ODbL)";

export type SchoolSource = {
  id: string; title: string | null; publisher: string | null; label: string | null; kind: string | null; url: string | null;
  retrievedAt: string | null; edition: string | null; pointsKind: string | null; terms: string | null; distribution: string | null;
  processing: string | null;
};
export type FeedSource = {
  id: string; kind: string | null; license: string | null; attribution: string | null; url: string | null;
  retrievedAt: string | null; validFrom: string | null; validTo: string | null;
};

const object = (value: unknown): Record<string, unknown> | null =>
  value && typeof value === "object" && !Array.isArray(value) ? value as Record<string, unknown> : null;
const text = (value: unknown): string | null => (typeof value === "string" && value.trim() ? value.trim() : null);
const list = (manifest: unknown, key: string): Record<string, unknown>[] => {
  const items = object(manifest)?.[key];
  return Array.isArray(items) ? items.map(object).filter((item): item is Record<string, unknown> => item !== null) : [];
};
const legacyOwnerRestriction = (manifest: unknown): boolean =>
  text(object(manifest)?.notice) === "Local/LAN use only (owner decision of 14 Dec 2026). The reuse terms of the source files (Warsaw, powiat piaseczynski) are not confirmed, so do not redistribute or deploy this data publicly.";
const legacySourceIds = new Set([
  "warsaw-plan-2026-2027", "warsaw-min-points-2026-2027", "omikron-powiat-piaseczynski-2026-2027",
  "piaseczno-thresholds-county-2024-2025", "piaseczno-thresholds-school-2025-2026",
]);

export function schoolSources(manifest: unknown): SchoolSource[] {
  return list(manifest, "source_details").flatMap((item) => {
    const id = text(item.id);
    return id ? [{
      id, title: text(item.title), publisher: text(item.publisher), label: text(item.label), kind: text(item.kind),
      url: safeUrl(item.source_url), retrievedAt: text(item.retrieved_at), edition: text(item.edition),
      pointsKind: text(item.points_kind), terms: text(item.terms_status),
      distribution: legacyOwnerRestriction(manifest) && legacySourceIds.has(id) && item.distribution === "local-only" ? null : text(item.distribution),
      processing: text(item.processing),
    }] : [];
  });
}

export function feedSources(manifest: unknown): FeedSource[] {
  return list(manifest, "sources").flatMap((item) => {
    const id = text(item.id);
    return id ? [{
      id, kind: text(item.kind), license: text(item.license), attribution: text(item.attribution), url: safeUrl(item.source_url),
      retrievedAt: text(item.retrieved_at), validFrom: text(item.service_valid_from), validTo: text(item.service_valid_to),
    }] : [];
  });
}

// Older owner-decision manifests are not evidence of source-imposed restrictions.
export function dataLabel(manifest: unknown): string | null {
  const file = object(manifest);
  if (!file) return null;
  if (file.demo === true) return "Dane demonstracyjne (syntetyczne): szkoły i progi są nieprawdziwe.";
  const legacySources = schoolSources(manifest);
  if ((legacyOwnerRestriction(manifest) && legacySources.length > 0
      && legacySources.every((source) => legacySourceIds.has(source.id) && source.distribution === null))
      || ("distribution" in file && file.distribution === null)) {
    return "Warunki ponownego użycia danych szkolnych są niepotwierdzone.";
  }
  if (file.distribution !== "local-only") return null;
  return "Dane lokalne, tylko do użytku lokalnego.";
}

export const termsText = (status: string | null): string =>
  status === "confirmed" ? "potwierdzone" : status === "unconfirmed" ? "niepotwierdzone"
    : status === "synthetic" ? "nie dotyczy (dane syntetyczne)" : status ?? NO_DATA;
export const kindText = (kind: string | null): string =>
  kind === "official_public" ? "oficjalne dane publiczne" : kind === "synthetic" ? "dane syntetyczne"
    : kind ? `inne (${kind})` : NO_DATA;
export const pointsKindText = (kind: string | null): string =>
  kind === "zakwalifikowani" ? "progi zakwalifikowanych" : kind === "przyjeci" ? "progi przyjętych" : kind ?? NO_THRESHOLD_TEXT;
export const distributionText = (distribution: string | null): string =>
  distribution === "local-only" ? "tylko do użytku lokalnego" : distribution ?? NO_DATA;

export function recordSourceText(record: { source: string | null; sourceKind: string | null; retrievedAt: string | null }): string {
  const source = record.source ? `${record.source} (${kindText(record.sourceKind)})` : NO_DATA;
  return `Źródło: ${source}, ${record.retrievedAt ? `pobrano ${record.retrievedAt}` : `data pobrania: ${NO_DATA}`}.`;
}
