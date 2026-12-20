import type { Map as MapLibre, MapMouseEvent } from "maplibre-gl";
import { length } from "../format";
import { number } from "../i18n/en";
import { distance } from "./draw";

type Point = [number, number];
const EARTH = 6_371_008;
const rad = Math.PI / 180;

/** Length of a line on the globe, in metres. */
export const lineLength = (points: Point[]) =>
  points.slice(1).reduce((sum, point, i) => sum + distance(points[i] ?? point, point), 0);

/** Area inside a ring on the globe, in square metres. */
export function ringArea(points: Point[]): number {
  if (points.length < 3) return 0;
  let sum = 0;
  points.forEach(([lon, lat], i) => {
    const [next, other] = points[(i + 1) % points.length] ?? [lon, lat];
    sum += (next - lon) * rad * (2 + Math.sin(lat * rad) + Math.sin(other * rad));
  });
  return Math.abs((sum * EARTH * EARTH) / 2);
}

export function areaText(squareMetres: number): string {
  if (squareMetres >= 1e6) return `${short(squareMetres / 1e6)} km²`;
  if (squareMetres >= 1e4) return `${short(squareMetres / 1e4)} ha`;
  return `${short(squareMetres)} m²`;
}
const short = (value: number) => number(Number(value.toPrecision(4)));

export interface Measured {
  length: string;
  area: string | null;
}

interface Events {
  sketch: (points: Point[] | null) => void;
  changed: (measured: Measured | null) => void;
  done: () => void;
}

/** Lets the user click along a way or around an area. Returns a function that ends it. */
export function measure(map: MapLibre, { sketch, changed, done }: Events): () => void {
  const canvas = map.getCanvas();
  const before = canvas.style.cursor;
  const points: Point[] = [];
  let finished = false;
  const tell = (more?: Point) => {
    const all = more ? [...points, more] : points;
    sketch(all.length > 1 ? all : null);
    const isRing = all.length > 2;
    changed(
      all.length > 1
        ? { length: length(lineLength(all)), area: isRing ? areaText(ringArea(all)) : null }
        : null,
    );
  };
  const at = ({ lngLat }: MapMouseEvent): Point => [lngLat.lng, lngLat.lat];
  const onClick = (event: MapMouseEvent) => {
    if (finished) {
      points.length = 0; // the next click begins anew
      finished = false;
    }
    points.push(at(event));
    tell();
  };
  const onMove = (event: MapMouseEvent) => {
    if (points.length > 0 && !finished) tell(at(event));
  };
  const onDouble = (event: MapMouseEvent) => {
    event.preventDefault(); // no zoom
    while (points.length > 1 && points.at(-1)?.join() === points.at(-2)?.join()) points.pop();
    finished = true;
    tell();
  };
  const onKey = (event: KeyboardEvent) => {
    if (event.key === "Escape") done();
  };
  canvas.style.cursor = "crosshair";
  map.on("click", onClick);
  map.on("mousemove", onMove);
  map.on("dblclick", onDouble);
  window.addEventListener("keydown", onKey);
  return () => {
    map.off("click", onClick);
    map.off("mousemove", onMove);
    map.off("dblclick", onDouble);
    window.removeEventListener("keydown", onKey);
    canvas.style.cursor = before;
    sketch(null);
    changed(null);
  };
}
