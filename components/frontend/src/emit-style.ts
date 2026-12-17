// Build-time script for the tile renderer: prints the basemap style it renders into raster tiles.
import { mapStyle } from "./map-style.ts";

const style = { ...mapStyle("pmtiles://local"), glyphs: "{fontstack}/{range}.pbf" };
// The browser used device fonts; the renderer has only the bundled Noto Sans glyphs.
process.stdout.write(JSON.stringify(style).replaceAll('["sans-serif"]', '["Noto Sans Regular"]'));
