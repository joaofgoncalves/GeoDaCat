import type { Area, Relation, SortKey } from "../api/client";
import { type Facet, narrower, nothing, type Search, type State } from "./state";

/** The search as part of the address, so that Back, Reload and bookmarks work. */

const FACETS: Facet[] = [
  "kind",
  "tag",
  "theme",
  "format",
  "crs",
  "geometry",
  "resolution",
  "position",
  "state",
  "mission",
  "level",
  "cloud",
  "tile",
  "hint",
];
const DAY = /^\d{4}-\d\d-\d\d$/;
const short = (value: number) => String(Number(value.toFixed(5)));

export function writeArea(area: Area): string {
  switch (area.type) {
    case "box":
      return `box:${[area.west, area.south, area.east, area.north].map(short)}`;
    case "circle":
      return `circle:${[area.lon, area.lat].map(short)},${Math.round(area.radius)}`;
    case "polygon":
      return `polygon:${area.points.flat().map(short)}`;
    case "dataset":
      return `dataset:${area.uid}`;
  }
}

export function readArea(text: string): Area | null {
  const [type, rest = ""] = text.split(":", 2);
  if (type === "dataset") return { type, uid: rest };
  const n = rest.split(",").map(Number);
  if (n.some((value) => !Number.isFinite(value))) return null;
  const [a = 0, b = 0, c = 0, d = 0] = n;
  if (type === "box" && n.length === 4) return { type, west: a, south: b, east: c, north: d };
  if (type === "circle" && n.length === 3) return { type, lon: a, lat: b, radius: c };
  if (type === "polygon" && n.length >= 6 && n.length % 2 === 0) {
    const points: [number, number][] = [];
    for (let i = 0; i < n.length; i += 2) points.push([n[i] ?? 0, n[i + 1] ?? 0]);
    return { type, points };
  }
  return null;
}

export function writeAddress(search: Search): string {
  const parts = new URLSearchParams();
  if (search.text.trim()) parts.set("q", search.text.trim());
  if (search.place) {
    const { source, folder, project, trail } = search.place;
    if (project) parts.set("project", [project, ...trail].join("/"));
    else parts.set("in", [source, folder ?? "", ...trail].join("/"));
  }
  if (search.follow) parts.set("area", "view");
  else if (search.area) parts.set("area", writeArea(search.area));
  if (search.areaName && !search.follow) parts.set("near", search.areaName);
  if (search.relation !== "intersects") parts.set("relation", search.relation);
  for (const facet of FACETS) {
    for (const value of search.choices[facet] ?? []) parts.append(facet, value);
  }
  if (search.years.some((year) => year !== null)) {
    parts.set("years", search.years.map((year) => year ?? "").join("-"));
  }
  if (search.days.some((day) => day !== null)) {
    parts.set("days", search.days.map((day) => day ?? "").join("_"));
  }
  if (search.fileDates) parts.set("dates", "file");
  if (search.rough) parts.set("rough", "1");
  if (search.sort) parts.set("sort", `${search.descending ? "-" : ""}${search.sort}`);
  return parts.toString();
}

type Workspace = Pick<State, "workspace" | "map"> & Partial<Pick<State, "mapsIn">>;

/** `#maps` is the list of maps, `#maps=3` that of a project, `#map=UID` one of them. Everything
 *  else is a search. */
export function readWorkspace(hash: string): Workspace {
  const parts = new URLSearchParams(hash.replace(/^#/, ""));
  if (parts.has("map")) return { workspace: "maps", map: parts.get("map") };
  const place = parts.get("maps");
  if (place === null) return { workspace: "data", map: null };
  return { workspace: "maps", map: null, mapsIn: place === "none" ? place : Number(place) || null };
}

export function writeWorkspace({ workspace, map, mapsIn }: Required<Workspace>): string | null {
  if (workspace === "data") return null;
  return map ? `map=${map}` : mapsIn ? `maps=${mapsIn}` : "maps";
}

export function readAddress(hash: string): Search {
  const parts = new URLSearchParams(hash.replace(/^#/, ""));
  const [source, folder, ...trail] = (parts.get("in") ?? "").split("/");
  const [project, ...projects] = (parts.get("project") ?? "").split("/");
  const area = parts.get("area") ?? "";
  const [from, to] = (parts.get("years") ?? "").split("-").map((year) => Number(year) || null);
  const days = (parts.get("days") ?? "").split("_").map((day) => (DAY.test(day) ? day : null));
  const sort = parts.get("sort") ?? "";
  const choices: Search["choices"] = {};
  for (const facet of FACETS) {
    if (parts.has(facet)) choices[facet] = parts.getAll(facet);
  }
  return {
    ...nothing,
    text: parts.get("q") ?? "",
    place: project
      ? { source: null, folder: null, project: Number(project), trail: projects }
      : source
        ? { source: Number(source), folder: Number(folder) || null, trail }
        : null,
    follow: area === "view",
    area: readArea(area),
    areaName: parts.get("near"),
    relation: (parts.get("relation") as Relation | null) ?? "intersects",
    choices,
    ...narrower([from ?? null, to ?? null], [days[0] ?? null, days[1] ?? null]),
    fileDates: parts.get("dates") === "file",
    rough: parts.has("rough"),
    sort: (sort.replace(/^-/, "") as SortKey) || null,
    descending: sort.startsWith("-"),
  };
}
