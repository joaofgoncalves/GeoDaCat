import type { LngLat, Map as MapLibre, MapMouseEvent } from "maplibre-gl";
import type { Area } from "../api/client";

export type Tool = "box" | "polygon" | "circle";
type Point = [number, number];

const EARTH = 6_371_000;
const STEPS = 72;
const CLOSE = 9; // pixels within which a click finishes the polygon
const SMALLEST = 4; // pixels; less is a click, not a drag
const rad = Math.PI / 180;

/** Distance on the globe in metres. */
export function distance([lon1, lat1]: Point, [lon2, lat2]: Point): number {
  const a =
    Math.sin(((lat2 - lat1) * rad) / 2) ** 2 +
    Math.cos(lat1 * rad) * Math.cos(lat2 * rad) * Math.sin(((lon2 - lon1) * rad) / 2) ** 2;
  return 2 * EARTH * Math.asin(Math.min(1, Math.sqrt(a)));
}

/** Corners of a circle, as it looks on the map. The server calculates its own, exact one. */
export function circleRing([lon, lat]: Point, radius: number): Point[] {
  const part = radius / EARTH;
  const sinLat = Math.sin(lat * rad);
  const cosLat = Math.cos(lat * rad);
  return Array.from({ length: STEPS + 1 }, (_, i) => {
    const angle = (2 * Math.PI * i) / STEPS;
    const y = Math.asin(sinLat * Math.cos(part) + cosLat * Math.sin(part) * Math.cos(angle));
    const x = Math.atan2(
      Math.sin(angle) * Math.sin(part) * cosLat,
      Math.cos(part) - sinLat * Math.sin(y),
    );
    return [lon + x / rad, y / rad];
  });
}

/** The outline to draw, or null when the server knows it better. */
export function ringOf(area: Area): Point[] | null {
  switch (area.type) {
    case "box": {
      const { west, south, east, north } = area;
      return [
        [west, south],
        [east, south],
        [east, north],
        [west, north],
        [west, south],
      ];
    }
    case "circle":
      return circleRing([area.lon, area.lat], area.radius);
    case "polygon": {
      const points = area.points as Point[];
      return points[0] ? [...points, points[0]] : null;
    }
    case "dataset":
      return null;
  }
}

/** The corners of what was drawn, clockwise from the top left, as a picture lies in them. */
export function cornersOf(area: Area): Point[] {
  if (area.type === "box") {
    const { west, south, east, north } = area;
    return [
      [west, north],
      [east, north],
      [east, south],
      [west, south],
    ];
  }
  return (ringOf(area) ?? []).slice(0, -1);
}

export const boundsOf = (ring: Point[]) => {
  const lons = ring.map(([lon]) => lon);
  const lats = ring.map(([, lat]) => lat);
  return [Math.min(...lons), Math.min(...lats), Math.max(...lons), Math.max(...lats)];
};

/** West, south, east and north of any shape. */
export function boundsOfShape(shape: GeoJSON.Geometry): number[] | null {
  const lons: number[] = [];
  const lats: number[] = [];
  const collect = (value: unknown): void => {
    if (!Array.isArray(value)) return;
    if (typeof value[0] === "number") {
      lons.push(value[0]);
      lats.push(value[1]);
    } else value.forEach(collect);
  };
  const add = (geometry: GeoJSON.Geometry): void => {
    if (geometry.type === "GeometryCollection") geometry.geometries.forEach(add);
    else collect(geometry.coordinates);
  };
  add(shape);
  if (lons.length === 0) return null;
  return [Math.min(...lons), Math.min(...lats), Math.max(...lons), Math.max(...lats)];
}

interface Events {
  /** The shape so far, to be drawn. */
  sketch: (ring: Point[] | null) => void;
  done: (area: Area | null) => void;
}

const at = ({ lng, lat }: LngLat): Point => [lng, Math.max(-85, Math.min(85, lat))];

/** Lets the user draw one area. Returns a function that gives the map back. */
export function draw(map: MapLibre, tool: Tool, { sketch, done }: Events): () => void {
  const canvas = map.getCanvas();
  const before = canvas.style.cursor;
  let start: MapMouseEvent | null = null;
  const corners: Point[] = [];

  const shape = (event: MapMouseEvent): Area | null => {
    if (!start) return null;
    const [a, b] = [at(start.lngLat), at(event.lngLat)];
    if (tool === "circle") {
      return { type: "circle", lon: a[0], lat: a[1], radius: Math.max(1, distance(a, b)) };
    }
    const [west, south, east, north] = boundsOf([a, b]) as [number, number, number, number];
    return { type: "box", west, south, east, north };
  };
  const onDown = (event: MapMouseEvent) => {
    if (tool === "polygon" || event.originalEvent.button !== 0) return;
    event.preventDefault(); // the map stays where it is
    start = event;
  };
  const onMove = (event: MapMouseEvent) => {
    if (tool === "polygon") {
      if (corners.length > 0) sketch([...corners, at(event.lngLat)]);
      return;
    }
    const area = shape(event);
    if (area) sketch(ringOf(area));
  };
  const onUp = (event: MapMouseEvent) => {
    const area = shape(event);
    const moved = start ? event.point.dist(start.point) : 0;
    start = null;
    if (area && moved >= SMALLEST) finish(area);
    else sketch(null);
  };
  const onClick = (event: MapMouseEvent) => {
    if (tool !== "polygon") return;
    const first = corners[0];
    if (first && corners.length >= 3 && map.project(first).dist(event.point) < CLOSE) {
      finish({ type: "polygon", points: corners });
      return;
    }
    corners.push(at(event.lngLat));
    sketch(corners);
  };
  const onDouble = (event: MapMouseEvent) => {
    event.preventDefault(); // no zoom
    // The double-click has already added its corner once or twice.
    const clean = corners.filter((point, i) => point.join() !== corners[i - 1]?.join());
    if (tool === "polygon" && clean.length >= 3) finish({ type: "polygon", points: clean });
  };
  const onKey = (event: KeyboardEvent) => {
    if (event.key === "Escape") finish(null);
    if (event.key === "Enter" && corners.length >= 3) finish({ type: "polygon", points: corners });
  };
  const stop = () => {
    map.off("mousedown", onDown);
    map.off("mousemove", onMove);
    map.off("mouseup", onUp);
    map.off("click", onClick);
    map.off("dblclick", onDouble);
    window.removeEventListener("keydown", onKey);
    canvas.style.cursor = before;
    sketch(null);
  };
  const finish = (area: Area | null) => {
    stop();
    done(area);
  };

  canvas.style.cursor = "crosshair";
  map.on("mousedown", onDown);
  map.on("mousemove", onMove);
  map.on("mouseup", onUp);
  map.on("click", onClick);
  map.on("dblclick", onDouble);
  window.addEventListener("keydown", onKey);
  return stop;
}
