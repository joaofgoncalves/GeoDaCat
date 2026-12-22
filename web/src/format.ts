import type { Details, Item } from "./api/client";
import { en, number } from "./i18n/en";

export function fileSize(bytes: number): string {
  const units = ["B", "KB", "MB", "GB", "TB"];
  let value = bytes;
  let unit = 0;
  while (value >= 1000 && unit < units.length - 1) {
    value /= 1000;
    unit += 1;
  }
  return `${value < 10 && unit > 0 ? value.toFixed(1) : number(Math.round(value))} ${units[unit]}`;
}

export function day(iso: string): string {
  return new Date(iso).toLocaleDateString("en-GB", {
    day: "numeric",
    month: "short",
    year: "numeric",
    // A date without a time is the same day everywhere.
    ...(iso.length === 10 && { timeZone: "UTC" }),
  });
}

/** What is known about when data are from: a day, a month, a year or a period, as ISO. */
export function dated(iso: string): string {
  const [from = "", to] = iso.split("/");
  const one = (part: string) => {
    if (part.length !== 7) return part.length === 4 ? part : day(part);
    return new Date(part).toLocaleDateString("en-GB", {
      month: "short",
      year: "numeric",
      timeZone: "UTC",
    });
  };
  if (to === undefined) return one(from);
  return to === ".." ? en.content.since(one(from)) : en.content.fromTo(one(from), one(to));
}

/** A moment in the time zone of satellites, or only the day when no more is known. */
export function moment(iso: string): string {
  if (!iso.includes("T")) return day(iso);
  return `${day(iso.slice(0, 10))}, ${iso.slice(11, 16)} UTC`;
}

export function length(metres: number): string {
  if (metres >= 1000) return `${significant(metres / 1000)} km`;
  if (metres >= 1) return `${significant(metres)} m`;
  return `${significant(metres * 100)} cm`;
}

function significant(value: number): string {
  return Number(value.toPrecision(3)).toLocaleString("en-GB", { maximumFractionDigits: 3 });
}

/** One short phrase for what is inside, for example "529 polygons" or "800 × 800 px, 3 bands". */
export function content(item: Item): string {
  if (item.mission && item.level) {
    return [item.mission, item.level, item.tile].filter(Boolean).join(" ");
  }
  if (item.kind === "raster") {
    if (!item.width) return ""; // a server draws it in any size
    const size = en.content.pixels(item.width ?? 0, item.height ?? 0);
    const bands = item.band_count ?? 0;
    return bands > 1 ? `${size}, ${en.content.bands(bands)}` : size;
  }
  const count = item.feature_count;
  if (item.kind === "pointcloud") return count === null ? "" : en.content.points(compact(count));
  if (item.kind === "project") return en.content.layers(count ?? 0);
  if (item.kind === "cad") return count === null ? "" : en.content.objects(compact(count));
  if (item.kind === "mesh") return count === null ? "" : en.content.triangles(compact(count));
  if (item.kind === "table") return count === null ? "" : en.content.rows(count);
  const shape = (item.geometry_type ?? "").replace(/^Multi /, "").replace(/ [ZM]+$/, "");
  const [one, many] = en.content.shapes[shape] ?? en.content.shapes.other ?? ["", ""];
  return count === null ? many : `${number(count)} ${count === 1 ? one : many}`;
}

/** The name a user gave it, or the one it has on disk. */
export const shownName = (item: Pick<Item, "name" | "title">) => item.title ?? item.name;

/** Scenes by their date, because that is what sets them apart. */
export const sceneName = (item: Pick<Item, "name" | "title" | "acquired" | "mission">) =>
  item.mission && item.acquired
    ? `${day(item.acquired.slice(0, 10))}, ${item.mission}`
    : shownName(item);

/** 1.2 million says more in a list than seven digits. */
export function compact(value: number): string {
  if (value < 100_000) return number(value);
  const [size, unit] = value < 1e9 ? [1e6, "M"] : [1e9, "G"];
  return `${Number((value / size).toPrecision(3))} ${unit}`;
}

export const hasTable = (item: Pick<Item, "kind" | "format">) =>
  item.kind === "vector" || item.kind === "table" || item.format === "DXF";

export function folderOf(item: Item): string {
  const inside = item.path.split("/").slice(0, -1).join(" / ");
  return inside ? `${item.source_name} / ${inside}` : item.source_name;
}

export function crsLabel(item: Item): string {
  return item.crs_code ?? item.crs_name ?? "";
}

export function extent(bounds: Details["bounds"]): string {
  if (!bounds) return "";
  const [west = 0, south = 0, east = 0, north = 0] = bounds;
  const digits = Math.max((east - west + 360) % 360, north - south) < 0.1 ? 4 : 2;
  const lon = (v: number) => `${Math.abs(v).toFixed(digits)}° ${v < 0 ? "W" : "E"}`;
  const lat = (v: number) => `${Math.abs(v).toFixed(digits)}° ${v < 0 ? "S" : "N"}`;
  return `${lon(west)} to ${lon(east)}, ${lat(south)} to ${lat(north)}`;
}

export function previewUrl(item: Pick<Item, "uid" | "preview_version">): string {
  return `/api/datasets/${item.uid}/preview?v=${encodeURIComponent(item.preview_version ?? "")}`;
}
