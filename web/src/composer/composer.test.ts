import { describe, expect, it } from "vitest";
import {
  addElement,
  addInset,
  addRelief,
  changeFrame,
  changeLayer,
  colourLayer,
  copyStyle,
  editLegend,
  type MapDocument,
  moveElement,
  moveLayer,
  moveLayerTo,
  panned,
  type RasterStyle,
  readScale,
  recolour,
  removeInset,
  resize,
  setRange,
  shifted,
  sizeName,
  swatchOf,
  turn,
  withCredits,
  zoomed,
} from "./document";
import { begin, did, redo, STEPS, undo } from "./history";
import { arrange } from "./page/position";

const line = {
  colour: "#2f66cf",
  width: 0.4,
  dash: "solid",
  casing: null,
  casing_width: 0.25,
} as const;
const doc: MapDocument = {
  version: 1,
  page: { width: 297, height: 210, margin: 10, background: "#ffffff" },
  font: "Segoe UI",
  layers: [
    {
      id: "a",
      kind: "vector",
      geometry: "line",
      dataset: "u1",
      name: "Roads",
      locked: false,
      visible: true,
      opacity: 1,
      blend: "normal",
      in_legend: true,
      style: {
        by: null,
        labels: null,
        point: { shape: "circle", size: 2, fill: "#2f66cf", outline: null },
        line,
        area: { pattern: "solid", pattern_colour: "#1b2530", fill: "#c9dcef", outline: line },
      },
    },
    {
      id: "b",
      kind: "raster",
      style: null,
      web: null,
      dataset: "u2",
      name: "DTM",
      locked: false,
      visible: true,
      opacity: 1,
      blend: "normal",
      in_legend: true,
    },
  ],
  frames: [
    {
      id: "main",
      role: "map",
      basemap: "none",
      notes: [],
      place_names: true,
      grid: null,
      letter: "",
      linked_to: null,
      hidden_layers: [],
      parent: null,
      scope: "country",
      locked: false,
      lock_scale: false,
      lock_centre: false,
      box: { anchor: "top-left", dx: 0, dy: 12, width: 277, height: 160 },
      centre: [-8.4, 41.5],
      scale: 25_000,
      crs: null,
      border: line,
    },
  ],
  elements: [
    {
      id: "n",
      kind: "north_arrow",
      panel: false,
      frame: "main",
      colour: "#1b2530",
      locked: false,
      visible: true,
      box: { anchor: "bottom-right", dx: 0, dy: 0, width: null, height: 12 },
    },
  ],
};

describe("undo", () => {
  it("goes back and forth, and a new step forgets what was undone", () => {
    let history = begin(1);
    history = did(did(history, 2), 3);
    expect(undo(history).present).toBe(2);
    expect(redo(undo(history)).present).toBe(3);
    expect(did(undo(history), 9).future).toEqual([]);
    expect(undo(begin(1))).toEqual(begin(1));
    expect(did(history, history.present)).toBe(history);
  });

  it("keeps the last hundred steps", () => {
    let history = begin(0);
    for (let i = 1; i <= 150; i += 1) history = did(history, i);
    expect(history.past).toHaveLength(STEPS);
    expect(history.past[0]).toBe(50);
  });
});

describe("the page", () => {
  it("adds credits once, including for a locator", () => {
    const main = doc.frames[0];
    if (!main) throw Error();
    const next = withCredits(addInset(doc, main, "locator"), doc);
    expect(next.elements.at(-1)?.kind).toBe("credits");
    expect(withCredits(next, doc)).toBe(next);
  });
  it("adds one movable shading layer", () => {
    const shaded = addRelief(doc);
    expect(addRelief(shaded)).toBe(shaded);
    expect(moveLayer(shaded, "relief1", 1).layers[1]).toMatchObject({
      kind: "relief",
      blend: "multiply",
    });
  });
  it("navigates linked maps from either map without changing their layer choices", () => {
    const main = doc.frames[0];
    if (!main) throw Error();
    const together = {
      ...doc,
      frames: [main, { ...main, id: "second", linked_to: "main", hidden_layers: ["a"] }],
    };
    const second = together.frames[1];
    if (!second) throw Error();
    const drag = panned(second, 5, 0, 0);
    expect(drag.centre).not.toEqual(main.centre);
    expect(changeFrame(together, "second", drag).frames[0]?.centre).toEqual(drag.centre);
    const moved = changeFrame(together, "second", { centre: [5, 6], scale: 900 });
    expect(moved.frames[0]).toMatchObject({ scale: 900, centre: [5, 6], hidden_layers: [] });
    expect(changeFrame(moved, "main", { lock_scale: true }).frames[1]).toMatchObject({
      lock_scale: true,
      hidden_layers: ["a"],
    });
    const split = changeFrame(moved, "second", { linked_to: null });
    expect(changeFrame(split, "second", { scale: 300 }).frames[0]?.scale).toBe(900);
  });
  it("keeps inset sizes when the main map grows", () => {
    const main = doc.frames[0];
    if (!main) throw Error();
    const next = addInset(doc, main, "locator");
    const large = resize(next, 420, 297);
    expect(large.frames[1]?.box).toEqual(next.frames[1]?.box);
    expect(large.frames[0]?.box.width).toBe(400);
    expect(removeInset(next, "inset1")).toEqual(doc);
  });
  it("locks zoom, pan, edits and stacking independently", () => {
    const fixed = changeFrame(doc, "main", { lock_scale: true });
    const moved = changeFrame(fixed, "main", { scale: 400, centre: [5, 6] });
    expect(moved.frames[0]).toMatchObject({ scale: 25000, centre: [5, 6] });
    const locked = changeLayer(doc, "a", { locked: true });
    expect(moveLayer(locked, "b", -1)).toBe(locked);
    expect(changeLayer(locked, "a", { opacity: 0 })).toBe(locked);
  });
  it("snaps and reanchors items, resizes and leaves locked items where they are", () => {
    const n = { id: "n", x: 275, y: 188, width: 12, height: 12 };
    const layout = { frames: [], legends: {}, grids: {}, elements: [n] };
    const moved = arrange(doc, layout, ["n"], -264, -177, 2);
    expect(moved.elements[0]?.box).toMatchObject({ anchor: "top-left", dx: 0, dy: 0 });
    expect(arrange(doc, layout, ["n"], 1, 2, 0, true).elements[0]?.box.height).toBe(14);
    const locked = structuredClone(doc);
    const item = locked.elements[0];
    if (item) item.locked = true;
    expect(arrange(locked, layout, ["n"], -50, 0)).toBe(locked);
  });

  it("snaps into an equal gap and moves several together", () => {
    const items = [
      { id: "one", x: 25, y: 20, width: 10, height: 10 },
      { id: "two", x: 65, y: 20, width: 10, height: 10 },
      { id: "n", x: 38, y: 37, width: 10, height: 10 },
    ];
    const layout = {
      frames: [{ id: "main", x: 10, y: 22, width: 277, height: 160 }],
      elements: items,
      legends: {},
      grids: {},
    };
    const moved = arrange(doc, layout, ["n"], 6, 0, 2);
    expect(moved.elements[0]?.box.dx).toBe(35);
    const group = arrange(doc, layout, ["n", "main"], 1, 2);
    expect(group.elements[0]?.box.dx).toBe(29);
    expect(group.frames[0]?.box.dx).toBe(1);
  });
  it("uses publication widths, respects margins and optionally scales type and lines", () => {
    expect(sizeName(175, 123)).toContain("175");
    expect(sizeName(180, 320)).toBe("16:9");
    expect(sizeName(210, 210)).toBe("Square");
    const bigger = resize(addElement(doc, "title"), 594, 420, true);
    expect(bigger.frames[0]?.box.width).toBe(554);
    expect(bigger.frames[0]?.border?.width).toBeCloseTo(0.8);
    expect(bigger.elements[1]).toMatchObject({ size: 32 });
    expect(doc.frames[0]?.border?.width).toBe(0.4);
    expect(resize(doc, 10, 10).page.margin).toBe(4);
    expect(resize(doc, 297, 210, false, 15).frames[0]?.box.width).toBe(267);
  });
  it("knows the names of sizes, whichever way it lies", () => {
    expect(sizeName(297, 210)).toBe("A4");
    expect(sizeName(841, 1189)).toBe("A0");
    expect(sizeName(100, 100)).toBeNull();
  });

  it("stretches only the map when it grows, and turns", () => {
    const a3 = resize(doc, 420, 297);
    expect(a3.frames[0]?.box).toMatchObject({ width: 400, height: 247, dy: 12 });
    expect(a3.frames[0]?.scale).toBeCloseTo((25000 * 160) / 247);
    const fixed = changeFrame(doc, "main", { lock_scale: true });
    expect(resize(fixed, 420, 297).frames[0]?.scale).toBe(25000);
    expect(a3.elements[0]?.box).toEqual(doc.elements[0]?.box);
    expect(turn(doc).page).toMatchObject({ width: 210, height: 297 });
  });
});

describe("layers and elements", () => {
  it("move up and down, but not beyond the ends", () => {
    expect(moveLayer(doc, "b", -1).layers.map((l) => l.id)).toEqual(["b", "a"]);
    expect(moveLayer(doc, "a", -1)).toBe(doc);
  });

  it("move to a place of their own, but not past a locked layer", () => {
    const three = addRelief(doc); // a, b, relief1 or another order
    const names = three.layers.map((l) => l.id);
    const [first, second, third] = names as [string, string, string];
    const order = (one: MapDocument) => one.layers.map((l) => l.id);
    expect(order(moveLayerTo(three, first, 2))).toEqual([second, third, first]);
    expect(order(moveLayerTo(three, third, 0))).toEqual([third, first, second]);
    expect(order(moveLayerTo(three, first, 99))).toEqual([second, third, first]);
    expect(moveLayerTo(three, first, 0)).toBe(three);
    expect(moveLayerTo(three, "unknown", 1)).toBe(three);
    const locked = changeLayer(three, second, { locked: true });
    expect(moveLayerTo(locked, first, 2)).toBe(locked);
  });

  it("show the colours of their classes in the list", () => {
    const layer = doc.layers[0];
    if (layer?.kind !== "vector") throw new Error("not a vector layer");
    expect(swatchOf(layer)).toBe(layer.style.line.colour);
    const one = (value: string, colour: string, visible = true) => ({
      value,
      name: value,
      colour,
      visible,
    });
    const by = {
      ...layer.style.by,
      classes: [one("1", "#111111"), one("2", "#222222", false), one("3", "#333333")],
    } as NonNullable<typeof layer.style.by>;
    const classed = { ...layer, style: { ...layer.style, by } };
    expect(swatchOf(classed)).toBe("linear-gradient(90deg, #111111 0% 50%, #333333 50% 100%)");
  });

  it("get one colour for lines and points and a lighter one for areas", () => {
    const layer = colourLayer(doc, "a", "#c2410c").layers[0];
    if (layer?.kind !== "vector") throw new Error("not a vector layer");
    expect(layer.style.line.colour).toBe("#c2410c");
    expect(layer.style.point.fill).toBe("#c2410c");
    expect(layer.style.area.fill).toBe("#eecabb");
    expect(colourLayer(doc, "b", "#000000")).toBe(doc);
  });

  it("move towards the middle from their corner", () => {
    expect(
      shifted({ anchor: "bottom-right", dx: 0, dy: 0, width: null, height: null }, 3, 2),
    ).toMatchObject({ dx: -3, dy: -2 });
    expect(shifted({ anchor: "top", dx: 0, dy: 0, width: null, height: null }, 3, 2)).toMatchObject(
      { dx: 3, dy: 2 },
    );
    expect(moveElement(doc, "n", -1, -1).elements[0]?.box).toMatchObject({ dx: 1, dy: 1 });
  });
});

describe("the map", () => {
  it("moves the other way than the hand, by the scale", () => {
    const frame = doc.frames[0];
    if (!frame) throw new Error("no map");
    const moved = panned(frame, 10, 0, 0); // 10 mm at 1 : 25,000 are 250 m
    expect(moved.centre[0]).toBeCloseTo(
      -8.4 - 250 / (111_320 * Math.cos((41.5 * Math.PI) / 180)),
      6,
    );
    expect(moved.centre[1]).toBe(41.5);
    expect(panned(frame, 0, 10, 0).centre[1]).toBeGreaterThan(41.5);
  });

  it("zooms by round scales", () => {
    expect(zoomed(25_000, true)).toBe(20_000);
    expect(zoomed(25_000, false)).toBe(50_000);
    expect(zoomed(23_817, true)).toBe(20_000);
    expect(readScale("1 : 25 000")).toBe(25_000);
    expect(readScale("25,000")).toBe(25_000);
    expect(readScale("nothing")).toBeNull();
  });
});

describe("map styles", () => {
  it("copies one compatible style in a single undoable edit", () => {
    const source = doc.layers[0];
    if (source?.kind !== "vector") throw new Error();
    const start = {
      ...doc,
      layers: [...doc.layers, { ...source, id: "c", dataset: "different", opacity: 0.2 }],
    };
    const result = copyStyle(start, source, "c");
    expect(result.layers[2]).toEqual({ ...source, id: "c", dataset: "different" });
    if (result.layers[2]?.kind !== "vector") throw Error();
    expect(result.layers[2].style).not.toBe(source.style);
    expect(start.layers[2]?.opacity).toBe(0.2);
    expect(copyStyle(doc, source, "b")).toBe(doc);
  });
  it("keeps a middle only while inside the chosen range", () => {
    const style: RasterStyle = {
      sun: null,
      mode: "stretched",
      ramp: "vik",
      bands: [1],
      ranges: [[-4, 4]],
      middle: 0,
      steps: 5,
      classes: [],
      reverse: false,
    };
    expect(setRange(style, 0, [4, 4])).toBe(style);
    expect(setRange(style, 0, [1, 4]).middle).toBeNull();
    expect(style.middle).toBe(0);
  });
  it("preserves hidden positions and value keys", () => {
    const items = [true, false, true].map((visible, value) => ({ visible, value, colour: "a" }));
    expect(recolour(items, ["a", "b", "c"], true)[2]?.colour).toBe("c");
    expect(recolour(items, ["a", "b", "c", "d", "e"], false)[1]).toEqual({
      ...items[1],
      colour: "c",
    });
  });
  it("moves and renames legend entries without changing the map", () => {
    const doc2 = addElement(doc, "legend");
    const key = doc2.elements.at(-1);
    if (key?.kind !== "legend") throw new Error();
    const items = ["a", "a/x", "a/y", "b"].map((key) => ({
      key,
      layer: key.slice(0, 1),
      visible: true,
      name: key,
    }));
    const edited = editLegend(key, items, "a/y", { name: "Water", visible: false }, -1);
    expect(edited.entries[1]).toEqual({ key: "a/y", name: "Water", visible: false });
    expect(key.entries).toEqual([]);
    expect(doc2.layers).toBe(doc.layers);
  });
});
