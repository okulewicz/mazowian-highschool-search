import type { LayerSpecification, StyleSpecification } from "maplibre-gl";

type RoadGroup = {
  id: string;
  classes: string[];
  minzoom: number;
  // Fill and casing widths in pixels at zoom 10, 14 and 19; tiles end at zoom 16 and are overzoomed beyond.
  fill: [number, number, number];
  casing: [number, number, number];
  fillColor: string;
  casingColor: string;
};

// Drawn bottom to top, so wider roads cover the junctions of narrower ones.
const ROAD_GROUPS: RoadGroup[] = [
  { id: "service", classes: ["service", "track"], minzoom: 13, fill: [0.2, 0.8, 7], casing: [0.4, 1.8, 9], fillColor: "#ffffff", casingColor: "#d1cabd" },
  { id: "minor", classes: ["unclassified", "residential", "living_street"], minzoom: 11, fill: [0.4, 1.8, 14], casing: [0.8, 3.2, 17], fillColor: "#ffffff", casingColor: "#c7bfb1" },
  { id: "tertiary", classes: ["tertiary", "tertiary_link"], minzoom: 10, fill: [0.7, 2.6, 18], casing: [1.2, 4.2, 21], fillColor: "#fffdf9", casingColor: "#bfb4a2" },
  { id: "secondary", classes: ["secondary", "secondary_link"], minzoom: 8, fill: [1, 3.2, 21], casing: [1.6, 5, 24], fillColor: "#fbe3b7", casingColor: "#c9a36a" },
  { id: "primary", classes: ["primary", "primary_link", "trunk", "trunk_link"], minzoom: 6, fill: [1.2, 3.8, 24], casing: [1.9, 5.6, 27], fillColor: "#f7cf8f", casingColor: "#bf8f4c" },
  { id: "motorway", classes: ["motorway", "motorway_link"], minzoom: 5, fill: [1.4, 4.4, 26], casing: [2.2, 6.2, 29], fillColor: "#eeb56f", casingColor: "#b27a35" },
];

const PATH_CLASSES = ["footway", "path", "pedestrian", "steps", "cycleway", "bridleway"];

const widthByZoom = ([at10, at14, at19]: [number, number, number]) =>
  ["interpolate", ["exponential", 1.5], ["zoom"], 10, at10, 14, at14, 19, at19] as never;

const widthWithExtra = (
  widths: [number, number, number],
  extra: number,
): [number, number, number] => [widths[0] + extra, widths[1] + extra, widths[2] + extra];

const roadLayer = (group: RoadGroup, part: "casing" | "fill"): LayerSpecification => ({
  id: `road-${group.id}-${part}`,
  type: "line",
  source: "local",
  "source-layer": "transportation",
  minzoom: group.minzoom,
  filter: ["in", ["get", "class"], ["literal", group.classes]],
  layout: { "line-cap": part === "fill" ? "round" : "butt", "line-join": "round" },
  paint: {
    "line-color": part === "fill" ? group.fillColor : group.casingColor,
    "line-width": widthByZoom(part === "fill" ? group.fill : group.casing),
  },
});

const roadFeatureCasing = (group: RoadGroup, feature: "bridge" | "tunnel"): LayerSpecification => ({
  id: `road-${group.id}-${feature}-casing`,
  type: "line",
  source: "local",
  "source-layer": "transportation",
  minzoom: group.minzoom,
  filter: ["all", ["in", ["get", "class"], ["literal", group.classes]], ["has", feature]],
  layout: { "line-join": "round" },
  paint: {
    "line-color": feature === "bridge" ? "#8f6c3e" : "#78736d",
    "line-width": widthByZoom(widthWithExtra(group.casing, feature === "bridge" ? 1 : 1.4)),
    "line-gap-width": widthByZoom(group.casing),
    ...(feature === "tunnel" ? { "line-dasharray": [1.5, 1.2] } : {}),
  },
});

// Sidewalks, paths and steps are a thin dashed hint from zoom 15, not roads.
const PATH_LAYER: LayerSpecification = {
  id: "road-paths",
  type: "line",
  source: "local",
  "source-layer": "transportation",
  minzoom: 15,
  filter: ["in", ["get", "class"], ["literal", PATH_CLASSES]],
  layout: { "line-join": "round" },
  paint: {
    "line-color": "#a79f93",
    "line-dasharray": [2, 2],
    "line-width": ["interpolate", ["exponential", 1.5], ["zoom"], 15, 0.6, 19, 2.2] as never,
  },
};

const ONEWAY_LAYER: LayerSpecification = {
  id: "road-oneway-arrows",
  type: "symbol",
  source: "local",
  "source-layer": "transportation",
  minzoom: 15,
  filter: ["in", ["get", "oneway"], ["literal", ["yes", "true", "1", "-1"]]],
  layout: {
    "symbol-placement": "line",
    "symbol-spacing": 160,
    "text-field": ["case", ["==", ["get", "oneway"], "-1"], "←", "→"],
    "text-font": ["sans-serif"],
    "text-size": 13,
    "text-rotation-alignment": "map",
    "text-keep-upright": false,
  },
  paint: {
    "text-color": "#545454",
    "text-halo-color": "#fffdf9",
    "text-halo-width": 1.5,
  },
};

const ROAD_LAYERS: LayerSpecification[] = [
  PATH_LAYER,
  ...ROAD_GROUPS.map((group) => roadLayer(group, "casing")),
  ...ROAD_GROUPS.map((group) => roadLayer(group, "fill")),
  ...ROAD_GROUPS.flatMap((group) => [
    roadFeatureCasing(group, "bridge"),
    roadFeatureCasing(group, "tunnel"),
  ]),
  ONEWAY_LAYER,
];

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
      ...ROAD_LAYERS,
      { id: "poi-schools", type: "circle", source: "local", "source-layer": "poi", minzoom: 11, filter: ["==", ["get", "class"], "school"], paint: { "circle-color": "#b3261e", "circle-radius": ["interpolate", ["linear"], ["zoom"], 11, 4, 16, 9], "circle-stroke-color": "#ffffff", "circle-stroke-width": 2 } },
      { id: "poi-stops", type: "circle", source: "local", "source-layer": "poi", minzoom: 13, filter: ["==", ["get", "class"], "stop"], paint: { "circle-color": "#0b57d0", "circle-radius": ["interpolate", ["linear"], ["zoom"], 13, 2.5, 16, 5], "circle-stroke-color": "#ffffff", "circle-stroke-width": 1.5 } },
      { id: "poi-school-labels", type: "symbol", source: "local", "source-layer": "poi", minzoom: 13, filter: ["all", ["has", "name"], ["==", ["get", "class"], "school"]], layout: { "text-field": ["get", "name"], "text-font": ["sans-serif"], "text-size": 12, "text-anchor": "top", "text-offset": [0, 0.8], "text-max-width": 8 }, paint: { "text-color": "#8c1d18", "text-halo-color": "#ffffff", "text-halo-width": 1.5 } },
      { id: "poi-stop-labels", type: "symbol", source: "local", "source-layer": "poi", minzoom: 15, filter: ["all", ["has", "name"], ["==", ["get", "class"], "stop"]], layout: { "text-field": ["get", "name"], "text-font": ["sans-serif"], "text-size": 11, "text-anchor": "top", "text-offset": [0, 0.7], "text-max-width": 8 }, paint: { "text-color": "#0b3d91", "text-halo-color": "#ffffff", "text-halo-width": 1.5 } },
      { id: "places", type: "symbol", source: "local", "source-layer": "place", filter: ["has", "name"], layout: { "text-field": ["get", "name"], "text-font": ["sans-serif"], "text-size": ["interpolate", ["linear"], ["zoom"], 5, 11, 12, 15], "text-max-width": 8 }, paint: { "text-color": "#344451", "text-halo-color": "#f5f2e9", "text-halo-width": 1.5 } },
      { id: "road-labels", type: "symbol", source: "local", "source-layer": "transportation", minzoom: 13, filter: ["has", "name"], layout: { "symbol-placement": "line", "text-field": ["get", "name"], "text-font": ["sans-serif"], "text-size": 11 }, paint: { "text-color": "#51545a", "text-halo-color": "#fffdf9", "text-halo-width": 1.5 } },
    ],
  };
}
