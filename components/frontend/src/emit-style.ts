// Build-time script for the tile renderer: prints the geometry-only basemap style it renders into raster tiles.
import { basemapStyle } from "./map-style.ts";

process.stdout.write(JSON.stringify(basemapStyle("pmtiles://local")));
