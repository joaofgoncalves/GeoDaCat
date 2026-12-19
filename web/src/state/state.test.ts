import { describe, expect, it } from "vitest";
import { initial, reduce } from "./state";

describe("reduce", () => {
  it("reverses the order when the same column is chosen twice", () => {
    const once = reduce(initial, { do: "sort", by: "size" });
    expect([once.sort, once.descending]).toEqual(["size", true]);
    expect(reduce(once, { do: "sort", by: "size" }).descending).toBe(false);
    expect(reduce(once, { do: "sort", by: "name" }).descending).toBe(false);
  });

  it("switches kinds on and off", () => {
    const on = reduce(initial, { do: "toggleKind", kind: "raster" });
    expect(on.kinds).toEqual(["raster"]);
    expect(reduce(on, { do: "toggleKind", kind: "raster" }).kinds).toEqual([]);
  });

  it("keeps the view and the selection when filters are cleared", () => {
    const state = { ...initial, text: "x", view: "gallery" as const, selected: "a" };
    const cleared = reduce(state, { do: "clearFilters" });
    expect([cleared.text, cleared.view, cleared.selected]).toEqual(["", "gallery", "a"]);
  });
});
