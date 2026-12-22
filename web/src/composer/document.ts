import type { components } from "../api/schema";
import { en } from "../i18n/en";

/** The server always sends every field, so none is missing here (ADR 15). */
type Whole<T> = T extends object ? { [K in keyof T]-?: Whole<T[K]> } : T;
type Schemas = components["schemas"];

export type MapDocument = Whole<Schemas["MapDocument"]>;
export type Layer = MapDocument["layers"][number];
export type MapFrame = MapDocument["frames"][number];
export type Element = MapDocument["elements"][number];
export type Box = Element["box"];
export type Anchor = Box["anchor"];
export type VectorStyle = Extract<Layer, { kind: "vector" }>["style"];

/** Standard sizes, upright, in millimetres. */
export const SIZES = [
  { name: "A5", width: 148, height: 210 },
  { name: "A4", width: 210, height: 297 },
  { name: "A3", width: 297, height: 420 },
  { name: "A2", width: 420, height: 594 },
  { name: "A1", width: 594, height: 841 },
  { name: "A0", width: 841, height: 1189 },
  { name: "Letter", width: 215.9, height: 279.4 },
  { name: "Tabloid", width: 279.4, height: 431.8 },
  { name: "16:9", width: 320, height: 180 },
  { name: en.composer.square, width: 210, height: 210 },
  ...[85, 120, 175].map((width) => ({
    name: `${en.composer.figure} ${width}`,
    width,
    height: Math.round((width * 7) / 10),
  })),
] as const;

export const ANCHORS: Anchor[] = [
  "top-left",
  "top",
  "top-right",
  "left",
  "middle",
  "right",
  "bottom-left",
  "bottom",
  "bottom-right",
];

const near = (a: number, b: number) => Math.abs(a - b) < 0.5;

/** The name of a page size, whichever way the page lies; null for an own size. */
export function sizeName(width: number, height: number): string | null {
  const found = SIZES.find(
    (size) =>
      (near(size.width, width) && near(size.height, height)) ||
      (near(size.width, height) && near(size.height, width)),
  );
  return found?.name ?? null;
}

export const isLandscape = (doc: MapDocument) => doc.page.width > doc.page.height;

/** Stretch the maps while keeping the fixed spaces above, beside and between them. */
export function resize(
  doc: MapDocument,
  width: number,
  height: number,
  enlarge = false,
  requestedMargin?: number,
): MapDocument {
  const factor = enlarge ? Math.min(width / doc.page.width, height / doc.page.height) : 1;
  const margin = Math.min(
    requestedMargin ?? doc.page.margin * factor,
    200,
    Math.min(width, height) / 2 - 1,
  );
  const innerW = width - 2 * margin,
    innerH = height - 2 * margin;
  const grow = innerW - (doc.page.width - 2 * doc.page.margin) * factor;
  const higher = innerH - (doc.page.height - 2 * doc.page.margin) * factor;
  const result = structuredClone(doc);
  result.page = { ...doc.page, width, height, margin };
  const maps = result.frames.filter((f) => f.role === "map");
  const columns = maps.length === 3 ? 3 : maps.length > 1 ? 2 : 1,
    rows = maps.length === 4 ? 2 : 1;
  const scaled = new Set<VectorStyle["line"]>();
  const line = (value: VectorStyle["line"] | null) => {
    if (value && !scaled.has(value)) {
      scaled.add(value);
      value.width = Math.min(20, value.width * factor);
      value.casing_width = Math.min(20, value.casing_width * factor);
    }
  };
  for (const frame of result.frames) {
    const box = frame.box;
    const previous = Math.min(box.width, box.height);
    box.width = Math.min(
      innerW,
      Math.max(1, box.width * factor + (frame.role === "map" ? grow / columns : 0)),
    );
    box.height = Math.min(
      innerH,
      Math.max(1, box.height * factor + (frame.role === "map" ? higher / rows : 0)),
    );
    const offset = (value: number, room: number, centred: boolean) =>
      centred
        ? Math.max(-room / 2, Math.min(room / 2, value * factor))
        : Math.max(0, Math.min(room, value * factor));
    box.dx = offset(box.dx, innerW - box.width, !/left|right/.test(box.anchor));
    box.dy = offset(box.dy, innerH - box.height, !/top|bottom/.test(box.anchor));
    // Keep the ground distance across the short side, even when turning the page.
    if (frame.role === "map" && !frame.lock_scale && !frame.linked_to) {
      frame.scale = Math.min(
        1e9,
        Math.max(1, (frame.scale * previous) / Math.min(box.width, box.height)),
      );
    }
    line(frame.border);
  }
  for (const frame of maps) {
    const lead = maps.find((m) => m.id === frame.linked_to);
    if (lead) frame.scale = lead.scale;
  }
  if (enlarge) {
    const font = (size: number) => Math.max(2, Math.min(300, size * factor));
    for (const item of result.elements) {
      if ("size" in item)
        item.size =
          item.kind === "credits" ? Math.max(5, Math.min(72, font(item.size))) : font(item.size);
      const box = item.box;
      box.dx = Math.max(-2000, Math.min(2000, box.dx * factor));
      box.dy = Math.max(-2000, Math.min(2000, box.dy * factor));
      if (box.width) box.width = Math.min(innerW, box.width * factor);
      if (box.height) box.height = Math.min(innerH, box.height * factor);
    }
    for (const layer of result.layers) {
      if (layer.locked) continue;
      if (layer.kind === "vector") {
        const { point, area, labels } = layer.style;
        point.size = Math.min(20, point.size * factor);
        line(point.outline);
        line(area.outline);
        line(layer.style.line);
        if (labels) labels.size = font(labels.size);
      } else if (layer.kind === "footprints") line(layer.style.outline);
    }
  }
  return result;
}

export function turn(doc: MapDocument): MapDocument {
  return resize(doc, doc.page.height, doc.page.width);
}

// ---------- layers ----------

/** Up is towards the top of the list, which is drawn last. */
export function addRelief(doc: MapDocument): MapDocument {
  if (doc.layers.length >= 30 || doc.layers.some((l) => l.kind === "relief")) return doc;
  const taken = new Set([...doc.layers, ...doc.frames, ...doc.elements].map((l) => l.id));
  let index = 1;
  while (taken.has(`relief${index}`)) index++;
  return {
    ...doc,
    layers: [
      {
        id: `relief${index}`,
        kind: "relief",
        name: en.composer.backgrounds.relief,
        visible: true,
        opacity: 0.65,
        locked: false,
        blend: "multiply",
        in_legend: false,
      },
      ...doc.layers,
    ],
  };
}

/** A layer dropped at another place of the list. Locked layers keep theirs, so none may jump over
 *  them. */
export function moveLayerTo(doc: MapDocument, id: string, to: number): MapDocument {
  const at = doc.layers.findIndex((layer) => layer.id === id);
  const target = Math.max(0, Math.min(doc.layers.length - 1, to));
  if (at < 0 || at === target) return doc;
  const [first, last] = at < target ? [at, target] : [target, at];
  if (doc.layers.slice(first, last + 1).some((layer) => layer.locked)) return doc;
  const layers = [...doc.layers];
  layers.splice(target, 0, ...layers.splice(at, 1));
  return { ...doc, layers };
}

export function moveLayer(doc: MapDocument, id: string, by: -1 | 1): MapDocument {
  const at = doc.layers.findIndex((layer) => layer.id === id);
  const to = at + by;
  if (
    doc.layers[at]?.locked ||
    doc.layers[to]?.locked ||
    at < 0 ||
    to < 0 ||
    to >= doc.layers.length
  )
    return doc;
  const layers = [...doc.layers];
  [layers[at], layers[to]] = [layers[to] as Layer, layers[at] as Layer];
  return { ...doc, layers };
}

export function changeLayer(doc: MapDocument, id: string, change: Partial<Layer>): MapDocument {
  if (doc.layers.find((l) => l.id === id)?.locked && change.locked !== false) return doc;
  return {
    ...doc,
    layers: doc.layers.map((layer) =>
      layer.id === id ? ({ ...layer, ...change } as Layer) : layer,
    ),
  };
}

export function removeLayer(doc: MapDocument, id: string): MapDocument {
  if (doc.layers.find((l) => l.id === id)?.locked) return doc;
  return {
    ...doc,
    layers: doc.layers.filter((layer) => layer.id !== id),
    frames: doc.frames.map((f) => ({
      ...f,
      hidden_layers: f.hidden_layers.filter((key) => key !== id),
    })),
  };
}

/** One colour for lines and points, a lighter one for areas. */
export function colourLayer(doc: MapDocument, id: string, colour: string): MapDocument {
  const layer = doc.layers.find((one) => one.id === id);
  if (!layer || layer.kind === "relief" || layer.kind === "raster") return doc;
  if (layer.kind === "footprints") {
    const outline = { ...(layer.style.outline ?? defaultLine), colour };
    return changeLayer(doc, id, { style: { ...layer.style, outline } });
  }
  const { style } = layer;
  const next: VectorStyle = {
    ...style,
    point: { ...style.point, fill: colour },
    line: { ...style.line, colour },
    area: {
      ...style.area,
      fill: lighter(colour),
      outline: { ...(style.area.outline ?? defaultLine), colour },
    },
  };
  return changeLayer(doc, id, { style: next });
}

const defaultLine = {
  colour: "#1b2530",
  width: 0.25,
  dash: "solid",
  casing: null,
  casing_width: 0.25,
} as const;

export function lighter(colour: string, share = 0.72): string {
  const value = Number.parseInt(colour.slice(1), 16);
  return `#${[16, 8, 0]
    .map((shift) => (value >> shift) & 255)
    .map((part) =>
      Math.round(part + (255 - part) * share)
        .toString(16)
        .padStart(2, "0"),
    )
    .join("")}`;
}

/** The colours of a vector layer as a small picture for the list: one, or a stripe of several. */
export function swatchOf(layer: Layer): string | undefined {
  if (layer.kind === "footprints") return undefined;
  if (layer.kind !== "vector") return undefined;
  const classes = layer.style.by?.classes.filter((one) => one.visible).slice(0, 4) ?? [];
  if (classes.length < 2) return classes[0]?.colour ?? layer.style.line.colour;
  const share = 100 / classes.length;
  const stops = classes.map((one, i) => `${one.colour} ${i * share}% ${(i + 1) * share}%`);
  return `linear-gradient(90deg, ${stops.join(", ")})`;
}

export const colourOf = (layer: Layer): string | null =>
  layer.kind === "vector"
    ? layer.style.line.colour
    : layer.kind === "footprints"
      ? (layer.style.outline?.colour ?? "#1b2530")
      : null;

// ---------- maps and elements ----------

export function changeFrame(doc: MapDocument, id: string, change: Partial<MapFrame>): MapDocument {
  const current = doc.frames.find((f) => f.id === id);
  if (!current) return doc;
  const next = { ...current, ...change };
  if (current.role === "locator") {
    next.scale = current.scale;
    next.centre = current.centre;
  }
  if (current.lock_scale) next.scale = current.scale;
  if (current.lock_centre) next.centre = current.centre;
  if (current.locked) next.box = current.box;
  next.scale = Math.max(1, Math.min(1e9, next.scale));
  if (Object.keys(change).every((k) => next[k as keyof MapFrame] === current[k as keyof MapFrame]))
    return doc;
  if (change.linked_to && change.linked_to !== current.linked_to) {
    const lead = doc.frames.find((f) => f.id === change.linked_to);
    if (!lead || lead.linked_to || lead === current) return doc;
    return {
      ...doc,
      frames: doc.frames.map((f) =>
        f === current
          ? {
              ...next,
              scale: lead.scale,
              centre: lead.centre,
              lock_scale: lead.lock_scale,
              lock_centre: lead.lock_centre,
            }
          : f,
      ),
    };
  }
  const root = next.linked_to ?? next.id;
  return {
    ...doc,
    frames: doc.frames.map((f) => {
      if (f === current) return next;
      if ((f.linked_to ?? f.id) !== root) return f;
      return {
        ...f,
        scale: next.scale,
        centre: next.centre,
        lock_scale: next.lock_scale,
        lock_centre: next.lock_centre,
      };
    }),
  };
}

export function addInset(
  doc: MapDocument,
  parent: MapFrame,
  role: "detail" | "locator",
): MapDocument {
  if (doc.frames.length >= 6 || parent.role !== "map") return doc;
  const taken = new Set([...doc.layers, ...doc.frames, ...doc.elements].map((e) => e.id));
  let index = 1;
  while (taken.has(`inset${index}`)) index++;
  const width = Math.min(48, (doc.page.width - 2 * doc.page.margin) * 0.29),
    height = Math.min(width * 0.8, (doc.page.height - 2 * doc.page.margin) * 0.34);
  const comparison = role === "locator" && doc.frames.filter((f) => f.role === "map").length > 1;
  const side = Math.min(21, width * 0.44, height * 0.62);
  const inset: MapFrame = {
    ...parent,
    id: `inset${index}`,
    basemap: "none",
    notes: [],
    place_names: true,
    grid: null,
    role,
    parent: parent.id,
    letter: "",
    linked_to: null,
    locked: false,
    lock_scale: false,
    lock_centre: false,
    scope: "country",
    scale: Math.max(1, parent.scale / 3),
    border: defaultLine,
    box: comparison
      ? { width: side, height: side, anchor: "bottom-right", dx: Math.min(14, width * 0.45), dy: 0 }
      : {
          width,
          height,
          anchor: role === "detail" ? "bottom-right" : "bottom-left",
          dx: 2,
          dy: Math.min(21, Math.max(0, doc.page.height - 2 * doc.page.margin - height)),
        },
  };
  return { ...doc, frames: [...doc.frames, inset] };
}
export function removeInset(doc: MapDocument, id: string): MapDocument {
  if (!doc.frames.some((f) => f.id === id && f.role !== "map" && !f.locked)) return doc;
  return {
    ...doc,
    frames: doc.frames.filter((f) => f.id !== id),
    elements: doc.elements.filter((e) => !("frame" in e && e.frame === id)),
  };
}

export function changeElement(doc: MapDocument, id: string, change: Partial<Element>): MapDocument {
  if (doc.elements.find((e) => e.id === id)?.locked && change.locked !== false && change.box)
    return doc;
  return {
    ...doc,
    elements: doc.elements.map((element) =>
      element.id === id ? ({ ...element, ...change } as Element) : element,
    ),
  };
}

const INK = "#1b2530";
const corner = (anchor: Anchor, height: number | null = null): Box => ({
  anchor,
  dx: 0,
  dy: 0,
  width: null,
  height,
});

/** A new element of this kind, in its usual place. Those of a map belong to the first one. */
export function addElement(doc: MapDocument, kind: Element["kind"]): MapDocument {
  const taken = new Set([...doc.layers, ...doc.frames, ...doc.elements].map((part) => part.id));
  let number = 1;
  while (taken.has(`e${number}`)) number += 1;
  const id = `e${number}`;
  const frame = doc.frames[0]?.id ?? "";
  const common = { id, locked: false, panel: false, visible: true, colour: INK };
  const made: Element | null =
    kind === "credits"
      ? {
          id,
          kind,
          locked: false,
          visible: true,
          panel: true,
          size: 6,
          box: { ...corner("bottom-left"), dx: 2, dy: 28 },
        }
      : kind === "logo"
        ? {
            id,
            kind,
            locked: false,
            visible: true,
            panel: false,
            picture: null,
            box: { ...corner("top-right"), width: 24 },
          }
        : kind === "title" ||
            kind === "text" ||
            kind === "sources" ||
            kind === "crs" ||
            kind === "date"
          ? {
              ...common,
              kind,
              frame: null,
              text:
                kind === "title"
                  ? en.composer.elementKinds.title
                  : kind === "text"
                    ? en.composer.elementKinds.text
                    : `{${kind}}`,
              size: kind === "title" ? 16 : 9,
              bold: kind === "title",
              italic: false,
              align: "left",
              box: {
                ...corner(
                  kind === "title"
                    ? "top-left"
                    : kind === "date"
                      ? "bottom-right"
                      : kind === "crs"
                        ? "bottom-left"
                        : "bottom",
                ),
                dy: kind === "title" ? 0 : 14,
                width:
                  kind === "sources" ? Math.min(115, doc.page.width - 2 * doc.page.margin) : null,
              },
            }
          : kind === "legend"
            ? {
                ...common,
                kind,
                size: 8,
                columns: 1,
                vertical: false,
                entries: [],
                box: { ...corner("top-right"), dx: 4, dy: 16 },
              }
            : !frame
              ? null
              : kind === "north_arrow"
                ? { ...common, kind, frame, box: corner("bottom-right", 12) }
                : {
                    ...common,
                    kind,
                    frame,
                    size: 8,
                    box: corner(kind === "scale" ? "bottom" : "bottom-left"),
                  };
  return made ? { ...doc, elements: [...doc.elements, made] } : doc;
}

/** A picture that was put onto the page, in the size that it would have on a screen. */
export function addLogo(doc: MapDocument, picture: number, pixels: number): MapDocument {
  const next = addElement(doc, "logo");
  const made = next.elements.at(-1);
  if (!made) return doc;
  const width = Math.round(Math.min(doc.page.width / 3, Math.max(10, (pixels * 25.4) / 96)));
  return changeElement(next, made.id, { picture, panel: true, box: { ...made.box, width } });
}

export function withCredits(doc: MapDocument, old: MapDocument) {
  const needed = (d: MapDocument) =>
    d.frames.some((f) => f.role === "locator" || f.basemap !== "none") ||
    d.layers.some((l) => l.kind === "relief");
  if (doc.elements.length >= 60 || doc.elements.some((e) => e.kind === "credits") || !needed(doc))
    return doc;
  if (
    needed(old) &&
    old.elements.some((e) => e.kind === "credits" && !doc.elements.includes(e)) &&
    old.frames === doc.frames
  )
    return doc;
  return addElement(doc, "credits");
}

export function removeElement(doc: MapDocument, id: string): MapDocument {
  if (doc.elements.find((e) => e.id === id)?.locked) return doc;
  return { ...doc, elements: doc.elements.filter((element) => element.id !== id) };
}

/** Offsets lead towards the middle of the page, and from the middle right and down. */
export function shifted(box: Box, right: number, down: number): Box {
  const [first, second] = box.anchor.split("-");
  const across = second ?? (first === "left" || first === "right" ? first : "");
  const vertical = first === "top" || first === "bottom" ? first : "";
  const round = (value: number) => Math.round(value * 10) / 10;
  return {
    ...box,
    dx: round(box.dx + (across === "right" ? -right : right)),
    dy: round(box.dy + (vertical === "bottom" ? -down : down)),
  };
}

export function moveElement(
  doc: MapDocument,
  id: string,
  right: number,
  down: number,
): MapDocument {
  const element = doc.elements.find((one) => one.id === id);
  if (!element) return doc;
  return changeElement(doc, id, { box: shifted(element.box, right, down) });
}

const METRES_PER_DEGREE = 111_320;

/** The map moved by a drag of some millimetres on paper. Exact enough for one movement; the
 *  server draws what lies at the new centre. `north` turns the movement where the map is turned. */
export function panned(frame: MapFrame, right: number, down: number, north: number): MapFrame {
  const turn = (north * Math.PI) / 180;
  const east = right * Math.cos(turn) + down * Math.sin(turn);
  const south = -right * Math.sin(turn) + down * Math.cos(turn);
  const metres = frame.scale / 1000;
  const [lon, lat] = frame.centre;
  const across = Math.max(0.05, Math.cos((lat * Math.PI) / 180)) * METRES_PER_DEGREE;
  const turned = lon - (east * metres) / across + 180;
  const last = frame.crs === "EPSG:3857" ? 85 : 89.9; // the poles are endlessly far away in it
  return {
    ...frame,
    centre: [
      turned - 360 * Math.floor(turned / 360) - 180,
      Math.max(-last, Math.min(last, lat + (south * metres) / METRES_PER_DEGREE)),
    ],
  };
}

/** Round scales to choose from. */
export const SCALES = [
  500, 1000, 2000, 2500, 5000, 10_000, 20_000, 25_000, 50_000, 100_000, 200_000, 250_000, 500_000,
  1_000_000, 2_000_000, 5_000_000, 10_000_000, 25_000_000, 50_000_000, 100_000_000,
];

/** Between them, so that one step changes about a quarter. */
const STEPS = [2, 3, 4, 5, 6, 7, 8].flatMap((power) =>
  [1, 1.25, 1.5, 2, 2.5, 3, 4, 5, 6, 8].map((one) => one * 10 ** power),
);

/** One step closer or farther, to the next round scale. */
export function zoomed(scale: number, closer: boolean): number {
  if (closer) return STEPS.findLast((one) => one < scale * 0.98) ?? scale / 1.25;
  return STEPS.find((one) => one > scale * 1.02) ?? scale * 1.25;
}

/** `1 : 23 846` says no more than `1 : 23 800`. */
export const tidyScale = (scale: number) =>
  scale < 1000 ? Math.round(scale) : Number(scale.toPrecision(3));

export const groupedScale = (scale: number) =>
  Math.round(scale).toLocaleString("en").replaceAll(",", "\u2009");

export const readScale = (text: string): number | null => {
  const value = Number(text.replace(/^1\s*:\s*/, "").replaceAll(/[\s\u2009,.]/g, ""));
  return Number.isFinite(value) && value >= 1 ? value : null;
};

export type RasterStyle = NonNullable<Extract<Layer, { kind: "raster" }>["style"]>;
export type Classification = NonNullable<VectorStyle["by"]>;
export type Legend = Extract<Element, { kind: "legend" }>;
export type LegendItem = Schemas["LegendItem"];

export function copyStyle(doc: MapDocument, source: Layer, target: string): MapDocument {
  if (
    !doc.layers.some(
      (layer) => layer.id === target && layer.kind === source.kind && source.id !== target,
    )
  )
    return doc;
  if (source.kind === "relief") return doc;
  return changeLayer(doc, target, {
    style: structuredClone(source.style),
    opacity: source.opacity,
    blend: source.blend,
  } as Partial<Layer>);
}

export function editLegend(
  element: Legend,
  items: LegendItem[],
  key: string,
  change: { name?: string | null; visible?: boolean },
  move = 0,
): Legend {
  const edits = new Map(element.entries.map((item) => [item.key, item]));
  const current = items.map(
    (item) => edits.get(item.key) ?? { key: item.key, name: null, visible: true },
  );
  const index = current.findIndex((item) => item.key === key);
  const original = current[index];
  const row = items[index];
  if (!original || !row) return element;
  current[index] = { ...original, ...change };
  const peers = items
    .map((item, i) => ({ item, i }))
    .filter(({ item }) =>
      row.layer === key
        ? item.layer === item.key
        : item.layer === row.layer && item.key !== row.layer,
    );
  const other = peers[peers.findIndex((p) => p.i === index) + move]?.i;
  if (move && other !== undefined) {
    const swap = current[other];
    if (swap) {
      current[other] = current[index] as Legend["entries"][number];
      current[index] = swap;
    }
  }
  const live = new Set(items.map((item) => item.key));
  return {
    ...element,
    entries: [...current, ...element.entries.filter((item) => !live.has(item.key))],
  };
}

export function setRange(
  style: RasterStyle,
  channel: number,
  limits: [number, number],
): RasterStyle {
  const [lo, hi] = limits;
  if (!(lo < hi && Number.isFinite(lo) && Number.isFinite(hi))) return style;
  const middle =
    style.middle !== null && style.middle > lo && style.middle < hi ? style.middle : null;
  return {
    ...style,
    middle,
    ranges: style.ranges.map((range, i) => (i === channel ? limits : range)),
  };
}

export function recolour<T extends { colour: string }>(
  classes: T[],
  colours: string[],
  categories: boolean,
): T[] {
  return classes.map((item, i) => {
    const at = categories
      ? i
      : Math.round((i * (colours.length - 1)) / Math.max(1, classes.length - 1));
    return { ...item, colour: colours[at] ?? item.colour };
  });
}
