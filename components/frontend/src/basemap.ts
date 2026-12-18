import type { RasterLayerSpecification, RasterSourceSpecification } from "maplibre-gl";

export const BASEMAP_ID = "basemap";

// The version (sha256 of the tile archive) keys the server-side raster cache; null when the manifest is unusable.
export function tileVersion(manifest: unknown): string | null {
  if (!manifest || typeof manifest !== "object" || !("schema_version" in manifest) || manifest.schema_version !== 1) return null;
  if (!("version" in manifest) || typeof manifest.version !== "string" || !/^[0-9a-f]{64}$/.test(manifest.version)) return null;
  if (!("tiles_sha256" in manifest) || typeof manifest.tiles_sha256 !== "string" || !/^[0-9a-f]{64}$/.test(manifest.tiles_sha256)) return null;
  return manifest.version;
}

// Bump when the rendered style changes: tiles are cached by browsers as immutable, so the URL must change too.
const STYLE_REVISION = 3;

export function basemapSource(version: string, origin: string, retina = false): RasterSourceSpecification {
  return {
    type: "raster",
    tiles: [`${origin}/tiles/raster/${version}/{z}/{x}/{y}${retina ? "@2x" : ""}.png?style=${STYLE_REVISION}`],
    tileSize: 256,
    minzoom: 1,
    maxzoom: 17,
    attribution: '© <a href="https://www.openstreetmap.org/copyright">OpenStreetMap contributors</a>; <a href="https://www.geofabrik.de/">Geofabrik GmbH</a> processing',
  };
}

export const BASEMAP_LAYER: RasterLayerSpecification = { id: BASEMAP_ID, type: "raster", source: BASEMAP_ID };
