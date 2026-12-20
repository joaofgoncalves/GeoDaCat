import type {
  ExpressionSpecification,
  GeoJSONSource,
  ImageSource,
  Map as MapLibre,
} from "maplibre-gl";
import type { MapAnswer } from "../api/client";
import { LAYER } from "./colouring";

/** Everything GeoDaCat draws on top of the background map. */

export const SHAPES = "footprints";
export const FILL = "footprints-fill";
const AREA = "search-area";
const FEATURE = "feature";
export const PREVIEW = "preview";
export const IMAGE = "image";
/** Every source that GeoDaCat adds to the background. */
export const OURS: ReadonlySet<unknown> = new Set([SHAPES, AREA, PREVIEW, IMAGE, FEATURE, LAYER]);
const HIGHLIGHT = "#d6246e";

type Point = [number, number];
type Corners = [Point, Point, Point, Point];

const empty: GeoJSON.FeatureCollection = { type: "FeatureCollection", features: [] };

// The colours of theme.css. The map cannot read CSS variables.
const LIGHT = {
  raster: "#a85b08",
  vector: "#2f66cf",
  pointcloud: "#7a4bbd",
  mesh: "#b8326f",
  project: "#2a7a4b",
  other: "#4b5b6b",
  accent: "#0a6670",
};
const DARK: typeof LIGHT = {
  raster: "#e29a4e",
  vector: "#7ba6f5",
  pointcloud: "#b595ee",
  mesh: "#ee7cab",
  project: "#62bd8a",
  other: "#a5b3c0",
  accent: "#55c2cd",
};
const byKind = ({ other, accent: _, ...kinds }: typeof LIGHT): ExpressionSpecification =>
  [
    "match",
    ["get", "kind"],
    ...Object.entries(kinds).flat(),
    other,
  ] as unknown as ExpressionSpecification;
const has = (state: string): ExpressionSpecification => [
  "boolean",
  ["feature-state", state],
  false,
];

export function addLayers(map: MapLibre, isDark: boolean) {
  const colours = isDark ? DARK : LIGHT;
  const colour = byKind(colours);
  if (map.getSource(SHAPES)) return;
  map.addSource(AREA, { type: "geojson", data: empty });
  map.addSource(SHAPES, { type: "geojson", data: empty, promoteId: "uid" });
  map.addLayer({
    id: "area-fill",
    type: "fill",
    source: AREA,
    paint: { "fill-color": colours.accent, "fill-opacity": 0.08 },
  });
  map.addLayer({
    id: FILL,
    type: "fill",
    source: SHAPES,
    paint: {
      "fill-color": colour,
      "fill-opacity": ["case", has("selected"), 0.12, has("hover"), 0.2, 0.05],
    },
  });
  map.addLayer({
    id: "footprints-line",
    type: "line",
    source: SHAPES,
    paint: {
      "line-color": colour,
      "line-width": ["case", has("hover"), 2.5, 1.2],
      "line-opacity": ["case", has("hover"), 1, 0.75],
    },
  });
  map.addLayer({
    id: "footprints-selected",
    type: "line",
    source: SHAPES,
    paint: { "line-color": colours.accent, "line-width": ["case", has("selected"), 3, 0] },
  });
  map.addLayer({
    id: "area-line",
    type: "line",
    source: AREA,
    paint: { "line-color": colours.accent, "line-width": 2, "line-dasharray": [2.5, 1.5] },
  });
  addFeatureLayers(map);
}

function addFeatureLayers(map: MapLibre) {
  map.addSource(FEATURE, { type: "geojson", data: empty });
  map.addLayer({
    id: "feature-fill",
    type: "fill",
    source: FEATURE,
    filter: ["==", ["geometry-type"], "Polygon"],
    paint: { "fill-color": HIGHLIGHT, "fill-opacity": 0.25 },
  });
  map.addLayer({
    id: "feature-line",
    type: "line",
    source: FEATURE,
    filter: ["!=", ["geometry-type"], "Point"],
    layout: { "line-cap": "round", "line-join": "round" },
    paint: { "line-color": HIGHLIGHT, "line-width": 3 },
  });
  map.addLayer({
    id: "feature-point",
    type: "circle",
    source: FEATURE,
    filter: ["==", ["geometry-type"], "Point"],
    paint: {
      "circle-color": HIGHLIGHT,
      "circle-radius": 7,
      "circle-stroke-color": "#ffffff",
      "circle-stroke-width": 2,
    },
  });
}

/** The shape of the row chosen in an attribute table. */
export function showFeature(map: MapLibre, geometry: GeoJSON.Geometry | null) {
  map
    .getSource<GeoJSONSource>(FEATURE)
    ?.setData(geometry ? { type: "Feature", properties: {}, geometry } : empty);
}

export function showShapes(map: MapLibre, shapes: MapAnswer["shapes"]) {
  // The API description does not spell out the geometries.
  const features = shapes as unknown as GeoJSON.Feature[];
  map.getSource<GeoJSONSource>(SHAPES)?.setData({ type: "FeatureCollection", features });
}

export function showArea(map: MapLibre, ring: Point[] | null) {
  const geometry: GeoJSON.Polygon | null = ring && { type: "Polygon", coordinates: [ring] };
  map
    .getSource<GeoJSONSource>(AREA)
    ?.setData(geometry ? { type: "Feature", properties: {}, geometry } : empty);
}

/** Lays a picture on the map, below all outlines. */
export function showPreview(map: MapLibre, picture: { url: string; corners: number[][] } | null) {
  if (!map.getSource(SHAPES)) return;
  const known = map.getSource<ImageSource>(PREVIEW);
  if (!picture) {
    if (known) {
      map.removeLayer(PREVIEW);
      map.removeSource(PREVIEW);
    }
    return;
  }
  const image = { url: picture.url, coordinates: picture.corners as Corners };
  if (known) {
    known.updateImage(image);
    return;
  }
  map.addSource(PREVIEW, { type: "image", ...image });
  map.addLayer(
    {
      id: PREVIEW,
      type: "raster",
      source: PREVIEW,
      paint: { "raster-opacity": 0.9, "raster-fade-duration": 150 },
    },
    map.getLayer(IMAGE) ? IMAGE : "area-fill",
  );
}
