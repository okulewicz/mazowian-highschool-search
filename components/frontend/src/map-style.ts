import type { StyleSpecification } from "maplibre-gl";

export function mapStyle(tileUrl: string): StyleSpecification {
  return {
    version: 8,
    sources: {
      local: {
        type: "vector",
        url: tileUrl,
        attribution: '© <a href="https://www.openstreetmap.org/copyright">OpenStreetMap contributors</a>; <a href="https://www.geofabrik.de/">Geofabrik GmbH</a> processing',
      },
    },
    layers: [
      { id: "background", type: "background", paint: { "background-color": "#f5f2e9" } },
      { id: "landuse", type: "fill", source: "local", "source-layer": "landuse", paint: { "fill-color": ["match", ["get", "class"], ["forest", "wood"], "#c9dfc2", ["residential", "commercial", "industrial"], "#e8e4db", "#dcead4"], "fill-opacity": 0.8 } },
      { id: "water", type: "fill", source: "local", "source-layer": "water", paint: { "fill-color": "#a8d1e2" } },
      { id: "waterway", type: "line", source: "local", "source-layer": "waterway", paint: { "line-color": "#9cc9dc", "line-width": ["interpolate", ["linear"], ["zoom"], 8, 0.5, 14, 2] } },
      { id: "buildings", type: "fill", source: "local", "source-layer": "building", paint: { "fill-color": "#d2ccc2", "fill-outline-color": "#c4bcb0" } },
      { id: "road-casing", type: "line", source: "local", "source-layer": "transportation", paint: { "line-color": "#c7bfb1", "line-width": ["interpolate", ["linear"], ["zoom"], 8, 0.8, 14, 4] } },
      { id: "roads", type: "line", source: "local", "source-layer": "transportation", paint: { "line-color": "#fffdf9", "line-width": ["interpolate", ["linear"], ["zoom"], 8, 0.4, 14, 2.5] } },
      { id: "major-roads", type: "line", source: "local", "source-layer": "transportation", filter: ["in", ["get", "class"], ["literal", ["motorway", "trunk", "primary", "secondary"]]], paint: { "line-color": "#d5a878", "line-width": ["interpolate", ["linear"], ["zoom"], 7, 0.8, 14, 2.5] } },
      { id: "places", type: "symbol", source: "local", "source-layer": "place", filter: ["has", "name"], layout: { "text-field": ["get", "name"], "text-font": ["sans-serif"], "text-size": ["interpolate", ["linear"], ["zoom"], 5, 11, 12, 15], "text-max-width": 8 }, paint: { "text-color": "#344451", "text-halo-color": "#f5f2e9", "text-halo-width": 1.5 } },
      { id: "road-labels", type: "symbol", source: "local", "source-layer": "transportation", minzoom: 13, filter: ["has", "name"], layout: { "symbol-placement": "line", "text-field": ["get", "name"], "text-font": ["sans-serif"], "text-size": 11 }, paint: { "text-color": "#51545a", "text-halo-color": "#fffdf9", "text-halo-width": 1.5 } },
    ],
  };
}
