import type {
  BackgroundLayerSpecification,
  LayerSpecification,
  SourceSpecification,
  StyleSpecification,
} from "maplibre-gl";
import { feature } from "topojson-client";
import type { GeometryCollection, Topology } from "topojson-specification";
import type { Basemaps } from "../api/client";
import { stored } from "../ui/stored";
import { asText } from "./credit";

const PATIENCE = 6000;

/** What lies under the data: a drawn map, pictures, heights, the outline that comes with
 * GeoDaCat, or a layer of a web service. The server knows all addresses (ADR 16). */
export const BASEMAPS = [
  "quiet",
  "streets",
  "satellite",
  "satellite-2016",
  "marble",
  "night",
  "relief",
  "outline",
] as const;
export type Basemap = (typeof BASEMAPS)[number];
export type Background = Basemap | `layer:${string}`;

export const isBasemap = (value: string): value is Basemap =>
  (BASEMAPS as readonly string[]).includes(value);

/** Before 1.0.1 there were only these two words, without quotes. */
const OLD: Record<string, Background> = { online: "quiet", offline: "outline" };
const KEY = "geodacat.basemap";
const old = OLD[localStorage.getItem(KEY) ?? ""];
if (old) localStorage.setItem(KEY, JSON.stringify(old));

export const chosenBackground = stored<Background>(KEY, "quiet");
/** Names of places and borders over pictures. */
export const withNames = stored("geodacat.basemapNames", true);

/** Pictures are dark in both themes, so what lies on them has to be light. */
export const isDarkBackground = (background: Background, isDark: boolean) =>
  background === "quiet" || background === "outline" || background === "relief"
    ? isDark
    : background !== "streets" && isBasemap(background);

export interface OwnLayer {
  tiles: string;
  credit: string;
}

/** Throws when the internet or the service cannot be reached. */
export async function styleOf(
  background: Background,
  {
    basemaps,
    isDark,
    names,
    own,
  }: {
    basemaps: Basemaps;
    isDark: boolean;
    names: boolean;
    own?: OwnLayer | undefined;
  },
): Promise<StyleSpecification> {
  if (background === "outline") return offlineStyle(isDark);
  if (background === "quiet" || background === "streets") {
    return load(basemaps[background][isDark ? "dark" : "light"]);
  }
  const under = { id: "ground", type: "background" } as const;
  if (background === "relief") {
    const heights = basemaps.tiles.find((one) => one.id === "relief");
    if (!heights) throw new Error("This basemap is not there");
    await firstTile(heights.url);
    const labels = names ? await namesOver(basemaps, isDark) : null;
    return {
      version: 8,
      ...labels?.look,
      sources: {
        ...labels?.sources,
        heights: {
          type: "raster-dem",
          encoding: "terrarium",
          tiles: [heights.url],
          tileSize: heights.size,
          maxzoom: heights.zoom,
          attribution: heights.credit,
        },
      },
      layers: [
        { ...under, paint: { "background-color": isDark ? "#2b343d" : "#eef0ee" } },
        {
          id: "hillshade",
          type: "hillshade",
          source: "heights",
          paint: {
            "hillshade-exaggeration": 0.55,
            "hillshade-shadow-color": isDark ? "#0b1014" : "#5b646c",
            "hillshade-highlight-color": isDark ? "#5d6a76" : "#ffffff",
            "hillshade-accent-color": isDark ? "#151c22" : "#8a929a",
          },
        },
        ...(labels?.layers ?? []),
      ],
    };
  }
  const picture = basemaps.tiles.find((one) => one.id === background);
  const [tiles, size, zoom, credit] = picture
    ? [picture.url, picture.size, picture.zoom, picture.credit]
    : [own?.tiles, 256, 22, asText(own?.credit ?? "")];
  if (!tiles) throw new Error("This basemap is not there");
  if (picture) await firstTile(picture.url);
  const isLight = !isDarkBackground(background, isDark);
  const labels = names && picture ? await namesOver(basemaps, true) : null;
  const ground: BackgroundLayerSpecification = {
    ...under,
    paint: { "background-color": isLight ? "#ffffff" : "#0b1a26" },
  };
  return {
    version: 8,
    ...labels?.look,
    sources: {
      ...labels?.sources,
      picture: {
        type: "raster",
        tiles: [tiles],
        tileSize: size,
        maxzoom: zoom,
        attribution: credit,
      },
    },
    layers: [
      ground,
      { id: "picture", type: "raster", source: "picture" },
      ...(labels?.layers ?? []),
    ],
  };
}

async function load(url: string): Promise<StyleSpecification> {
  const answer = await fetch(url, { signal: AbortSignal.timeout(PATIENCE) });
  if (!answer.ok) throw new Error(`The map service answered ${answer.status}`);
  return (await answer.json()) as StyleSpecification;
}

/** The whole world in one tile says whether the service can be reached. */
async function firstTile(url: string) {
  const address = url.replace("{z}", "0").replace("{x}", "0").replace("{y}", "0");
  const answer = await fetch(address, { signal: AbortSignal.timeout(PATIENCE) });
  if (!answer.ok) throw new Error(`The map service answered ${answer.status}`);
}

interface Names {
  look: Pick<StyleSpecification, "glyphs" | "sprite">;
  sources: Record<string, SourceSpecification>;
  layers: LayerSpecification[];
}

/** The names and borders of the quiet map. Pictures are of use without them too. */
async function namesOver(basemaps: Basemaps, isDark: boolean): Promise<Names | null> {
  try {
    const style = await load(basemaps.quiet[isDark ? "dark" : "light"]);
    const layers = style.layers.flatMap((layer) => over(layer, isDark));
    const used = new Set(layers.map((layer) => ("source" in layer ? layer.source : "")));
    const sources = Object.entries(style.sources).filter(([name]) => used.has(name));
    const { glyphs, sprite } = style;
    return {
      look: { ...(glyphs && { glyphs }), ...(sprite && { sprite }) },
      sources: Object.fromEntries(sources),
      layers,
    };
  } catch {
    return null;
  }
}

function over(layer: LayerSpecification, isDark: boolean): LayerSpecification[] {
  if (layer.type === "symbol" && layer.layout?.["text-field"]) {
    const halo = isDark ? "rgba(8, 18, 26, 0.8)" : "rgba(255, 255, 255, 0.85)";
    const text = isDark ? "#ffffff" : "#2d3843";
    const paint = { ...layer.paint, "text-color": text, "text-halo-color": halo };
    return [{ ...layer, paint: { ...paint, "text-halo-width": 1.3, "text-opacity": 1 } }];
  }
  if (layer.type === "line" && /boundary|admin|border/.test(layer.id)) {
    const colour = isDark ? "rgba(255, 255, 255, 0.55)" : "rgba(60, 72, 84, 0.6)";
    return [{ ...layer, paint: { ...layer.paint, "line-color": colour } }];
  }
  return [];
}

/** Coastlines and borders that come with GeoDaCat (Natural Earth, public domain). */
export async function offlineStyle(isDark: boolean): Promise<StyleSpecification> {
  const [sea, land, line] = isDark
    ? ["#10161b", "#232c35", "#42505c"]
    : ["#dfe6eb", "#f6f7f6", "#c3ccd3"];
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
      { id: "sea", type: "background", paint: { "background-color": sea } },
      { id: "land", type: "fill", source: "world", paint: { "fill-color": land } },
      {
        id: "borders",
        type: "line",
        source: "world",
        paint: { "line-color": line, "line-width": 0.8 },
      },
    ],
  };
}
