import type { StyleSpecification } from "maplibre-gl";
import { feature } from "topojson-client";
import type { GeometryCollection, Topology } from "topojson-specification";

const ONLINE = "https://tiles.openfreemap.org/styles/positron";
const PATIENCE = 6000;
const KEY = "geodacat.basemap";

export type Basemap = "online" | "offline";

export const chosenBasemap = (): Basemap =>
  localStorage.getItem(KEY) === "offline" ? "offline" : "online";

export const chooseBasemap = (basemap: Basemap) => localStorage.setItem(KEY, basemap);

/** Throws when the internet or the map service cannot be reached. */
export async function onlineStyle(): Promise<StyleSpecification> {
  const answer = await fetch(ONLINE, { signal: AbortSignal.timeout(PATIENCE) });
  if (!answer.ok) throw new Error(`The map service answered ${answer.status}`);
  return (await answer.json()) as StyleSpecification;
}

/** Coastlines and borders that come with GeoDaCat (Natural Earth, public domain). */
export async function offlineStyle(): Promise<StyleSpecification> {
  const { default: world } = await import("world-atlas/countries-110m.json");
  const topology = world as unknown as Topology<{ countries: GeometryCollection }>;
  return {
    version: 8,
    sources: {
      world: {
        type: "geojson",
        data: feature(topology, topology.objects.countries),
        attribution: "Natural Earth",
      },
    },
    layers: [
      { id: "sea", type: "background", paint: { "background-color": "#dfe6eb" } },
      { id: "land", type: "fill", source: "world", paint: { "fill-color": "#f6f7f6" } },
      {
        id: "borders",
        type: "line",
        source: "world",
        paint: { "line-color": "#c3ccd3", "line-width": 0.8 },
      },
    ],
  };
}
