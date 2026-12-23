import { describe, expect, it } from "vitest";
import type { SavedSearch } from "../api/client";
import { fullPane } from "../shell/layout";
import { readAddress, readWorkspace, writeAddress, writeWorkspace } from "./address";
import { searchOf } from "./saved";
import {
  filterCount,
  initial,
  isMarked,
  markedCount,
  nothing,
  queryOf,
  rangeOf,
  reduce,
  type Search,
  selectionOf,
  sortOf,
} from "./state";

describe("reduce", () => {
  it("ranks by match only when there is something to match", () => {
    expect(sortOf(initial)).toBe("name");
    const searching = reduce(initial, { do: "text", text: "roads" });
    expect(sortOf(searching)).toBe("best");
    const bySize = reduce(searching, { do: "sort", by: "size" });
    expect([sortOf(bySize), bySize.descending]).toEqual(["size", true]);
    expect(reduce(bySize, { do: "sort", by: "size" }).descending).toBe(false);
    expect(sortOf(reduce(bySize, { do: "sort", by: "best" }))).toBe("best");
  });

  it("keeps a message that comes at the moment when another one leaves", () => {
    const before = reduce(initial, { do: "notify", text: "This background cannot be reached." });
    const after = reduce(before, { do: "notify", text: "“town hall” put on 3 datasets.", undo: 1 });
    // The first has faded out and says so, but by now the second has taken its place.
    const left = reduce(after, { do: "dismiss", notice: before.notice });
    expect(left.notice?.text).toBe("“town hall” put on 3 datasets.");
    expect(reduce(left, { do: "dismiss", notice: left.notice }).notice).toBeNull();
  });

  it("switches values on and off and keeps the others", () => {
    const one = reduce(initial, { do: "toggle", facet: "kind", value: "raster" });
    const two = reduce(one, { do: "toggle", facet: "crs", value: "EPSG:3763" });
    expect(queryOf(two).choices).toMatchObject({ kind: ["raster"], crs: ["EPSG:3763"] });
    const off = reduce(two, { do: "toggle", facet: "kind", value: "raster" });
    expect(queryOf(off).choices?.kind).toBeUndefined();
  });

  it("remembers what was taken out of everything", () => {
    const all = reduce(initial, { do: "markAll" });
    const but = reduce(all, { do: "mark", uids: ["a", "b"], on: false });
    expect([markedCount(but, 635), isMarked(but, "a"), isMarked(but, "c")]).toEqual([
      633,
      false,
      true,
    ]);
    const again = reduce(but, { do: "mark", uids: ["b"], on: true });
    expect(selectionOf(again)).toEqual({ query: queryOf(again), without: ["a"] });
    expect(reduce(again, { do: "text", text: "x" }).spared.size).toBe(0);
    const few = reduce(initial, { do: "mark", uids: ["a", "b"], on: true });
    expect(selectionOf(reduce(few, { do: "mark", uids: ["a"], on: false }))).toEqual({
      uids: ["b"],
    });
  });

  it("moves the area with the map only while following it", () => {
    const box: [number, number, number, number] = [1, 2, 3, 4];
    expect(reduce(initial, { do: "moved", box }).area).toBeNull();
    const following = reduce(reduce(initial, { do: "follow", on: true }), { do: "moved", box });
    expect(following.area).toEqual({ type: "box", west: 1, south: 2, east: 3, north: 4 });
    const drawn = { type: "circle", lon: 0, lat: 0, radius: 5 } as const;
    expect(reduce(following, { do: "area", area: drawn }).follow).toBe(false);
  });

  it("clears the search but keeps the view, the selection and the pictures", () => {
    const state = {
      ...initial,
      text: "x",
      view: "gallery" as const,
      selected: "a",
      pictures: true,
    };
    const cleared = reduce(state, { do: "clear" });
    expect([cleared.text, cleared.view, cleared.selected, cleared.pictures]).toEqual([
      "",
      "gallery",
      "a",
      true,
    ]);
  });
});

describe("attribute table", () => {
  const open = reduce(initial, { do: "openTable", uid: "a", name: "Roads" });

  it("opens beside the results and keeps the chosen row while looking at them", () => {
    expect([open.pane, open.selected]).toEqual(["table", "a"]);
    const chosen = reduce(open, { do: "row", fid: 7 });
    const back = reduce(reduce(chosen, { do: "pane", pane: "results" }), {
      do: "openTable",
      uid: "a",
      name: "Roads",
    });
    expect([back.pane, back.table?.row]).toEqual(["table", 7]);
    expect(reduce(chosen, { do: "openTable", uid: "b", name: "Trees" }).table?.row).toBeNull();
  });

  it("gives the space back when closed", () => {
    const closed = reduce(open, { do: "closeTable" });
    expect([closed.pane, closed.table, closed.selected]).toEqual(["results", null, "a"]);
  });
});

describe("the address of maps", () => {
  it.each([
    ["maps", { workspace: "maps", map: null, mapsIn: null }],
    ["maps=3", { workspace: "maps", map: null, mapsIn: 3 }],
    ["maps=none", { workspace: "maps", map: null, mapsIn: "none" }],
  ] as const)("keeps the place: %s", (address, state) => {
    expect(writeWorkspace(state)).toBe(address);
    expect(readWorkspace(`#${address}`)).toEqual(state);
  });

  it("leads back to the same project after a map", () => {
    const list = reduce(initial, { do: "workspace", workspace: "maps", mapsIn: 3 });
    const open = reduce(list, { do: "workspace", ...readWorkspace("#map=u") });
    expect([open.map, open.mapsIn]).toEqual(["u", 3]);
    expect(reduce(open, { do: "workspace", workspace: "maps" })).toMatchObject({
      map: null,
      mapsIn: 3,
    });
  });
});

describe("address", () => {
  it("brings back the whole search", () => {
    const search: Search = {
      ...nothing,
      text: 'estradas "de ferro" & mais',
      place: { source: 3, folder: 17, trail: ["Câmara", "Rios"] },
      area: { type: "circle", lon: -9.14, lat: 38.72, radius: 25000 },
      areaName: "Évora",
      relation: "within",
      choices: { kind: ["raster", "vector"], theme: [""] },
      years: [2018, null],
      sort: "size",
      descending: true,
    };
    expect(readAddress(`#${writeAddress(search)}`)).toEqual(search);
  });

  it("knows every kind of area", () => {
    const areas: Search["area"][] = [
      { type: "box", west: -9.5, south: 38, east: -9, north: 39 },
      {
        type: "polygon",
        points: [
          [0, 0],
          [1, 0],
          [1, 1],
        ],
      },
      { type: "dataset", uid: "01900000-0000-7000-8000-000000000000" },
    ];
    for (const area of areas) {
      expect(readAddress(writeAddress({ ...nothing, area })).area).toEqual(area);
    }
  });

  it("ignores what it does not understand", () => {
    expect(readAddress("#area=circle:a,b&years=x")).toEqual(nothing);
    expect(readAddress("")).toEqual(nothing);
  });
});

describe("panes", () => {
  const closed = { left: true, details: true, map: true, list: false };

  it("know which of them has all the space", () => {
    expect(fullPane(closed)).toBe("list");
    expect(fullPane({ ...closed, map: false, list: true })).toBe("map");
    expect(fullPane({ ...closed, details: false })).toBeNull();
    expect(fullPane({ ...closed, map: false })).toBeNull();
  });

  it("say how many filters are set when these are out of sight", () => {
    const state = { ...nothing, choices: { kind: ["raster"], tag: ["a", "b"] }, text: "x" };
    expect(filterCount(state)).toBe(3);
    expect(filterCount({ ...state, years: [1990, null] })).toBe(4);
    expect(filterCount(nothing)).toBe(0);
  });
});

describe("dates", () => {
  const range = (from: string | null, to: string | null, before: Partial<Search> = {}) =>
    reduce({ ...initial, ...before }, { do: "range", range: [from, to] });

  it("are years as long as both ends are", () => {
    expect(range("2001", "2005")).toMatchObject({ years: [2001, 2005], days: [null, null] });
    expect(range(null, "2005")).toMatchObject({ years: [null, 2005], days: [null, null] });
  });

  it("are days as soon as one end is a month or a day", () => {
    const march = range("2005-03", "2005-03");
    expect(march).toMatchObject({ years: [null, null], days: ["2005-03-01", "2005-03-31"] });
    expect(range("2001", "2005-03-14").days).toEqual(["2001-01-01", "2005-03-14"]);
    expect(rangeOf(march)).toEqual(["2005-03-01", "2005-03-31"]);
    expect(filterCount(march)).toBe(1);
  });

  it("drop the end that was there before when they are the wrong way round", () => {
    const before: Partial<Search> = { years: [2001, 2005] };
    expect(rangeOf(range("2010", "2005", before))).toEqual(["2010", null]);
    expect(rangeOf(range("2001", "1999", before))).toEqual([null, "1999"]);
    expect(rangeOf(range("2005-06", "2005", before))).toEqual(["2005-06-01", "2005-12-31"]);
  });

  it("stay in the address, with what they are the dates of", () => {
    const search: Search = {
      ...nothing,
      days: ["2005-03-14", null],
      fileDates: true,
      rough: true,
    };
    expect(readAddress(`#${writeAddress(search)}`)).toEqual(search);
    expect(queryOf({ ...initial, ...search }).choices).toMatchObject({
      day_from: "2005-03-14",
      date_of: "file",
      day_touches: true,
    });
  });

  it("are understood from the time when years and days could go together", () => {
    const old = readAddress("#years=2004-2005&days=2005-03-01_");
    expect(rangeOf(old)).toEqual(["2005-03-01", "2005-12-31"]);
    expect(readAddress("#years=2004-2005").years).toEqual([2004, 2005]);
    const choices = { year_from: 2004, year_to: null, day_from: null, day_to: "2005-03-01" };
    const saved = searchOf({ query: { choices }, view: {}, trail: [] } as unknown as SavedSearch);
    expect(saved && rangeOf(saved)).toEqual(["2004-01-01", "2005-03-01"]);
    expect([saved?.fileDates, saved?.rough]).toEqual([false, false]);
  });
});
