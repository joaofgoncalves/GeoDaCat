import { describe, expect, it } from "vitest";
import type { Project, SavedSearch } from "../api/client";
import { readAddress, writeAddress } from "../state/address";
import { searchOf } from "../state/saved";
import { initial, isMarked, nothing, placeOf, queryOf, reduce, selectionOf } from "../state/state";
import { flat, possibleParents, treeOf } from "./projectTree";
import { filledIn, reasons, sayStep, splitTags } from "./words";

const project = (id: number, name: string, parent_id: number | null = null): Project => ({
  id,
  name,
  parent_id,
  description: "",
  datasets: 0,
  maps: 0,
});
const tree = treeOf([project(1, "A"), project(2, "B", 1), project(3, "C", 2), project(4, "D")]);

describe("projects", () => {
  it("form a tree that knows the way to each of them", () => {
    expect(flat(tree).map((branch) => branch.trail.join("/"))).toEqual(["A", "A/B", "A/B/C", "D"]);
    expect(flat(tree).map((branch) => branch.depth)).toEqual([0, 1, 2, 0]);
  });

  it("can go anywhere but into themselves", () => {
    const names = (id: number | null) => possibleParents(tree, id).map((b) => b.project.name);
    expect(names(2)).toEqual(["A", "D"]);
    expect(names(1)).toEqual(["D"]);
    expect(names(null)).toHaveLength(4);
  });

  it("are a place to search in, also in the address", () => {
    const state = reduce(initial, { do: "go", place: placeOf(2, ["A", "B"]) });
    expect(queryOf(state)).toMatchObject({ project: 2, source: null, folder: null });
    expect(readAddress(writeAddress(state)).place).toEqual(state.place);
    const back = reduce(state, {
      do: "go",
      place: { source: 5, folder: null, trail: ["Data"] },
    });
    expect(queryOf(back)).toMatchObject({ project: null, source: 5 });
  });
});

describe("picking several datasets", () => {
  const two = reduce(initial, { do: "mark", uids: ["a", "b"], on: true });

  it("adds and removes", () => {
    expect(selectionOf(two)).toEqual({ uids: ["a", "b"] });
    expect(selectionOf(reduce(two, { do: "mark", uids: ["a"], on: false }))).toEqual({
      uids: ["b"],
    });
  });

  it("takes the search itself when all are meant", () => {
    const all = reduce(reduce(initial, { do: "text", text: "roads" }), { do: "markAll" });
    expect(selectionOf(all)).toEqual({ query: queryOf(all), without: [] });
    expect(isMarked(all, "never loaded")).toBe(true);
  });

  it("ends when other results are shown, but not when one of them is looked at", () => {
    expect(reduce(two, { do: "select", uid: "c" }).marked.size).toBe(2);
    expect(reduce(two, { do: "sort", by: "size" }).marked.size).toBe(2);
    expect(reduce(two, { do: "text", text: "x" }).marked.size).toBe(0);
    const all = reduce(two, { do: "markAll" });
    expect(reduce(all, { do: "toggle", facet: "tag", value: "x" }).allMarked).toBe(false);
  });
});

describe("fields", () => {
  it("split what was typed into tags", () => {
    expect(splitTags(" roads, Lisboa; 2019 ,, ")).toEqual(["roads", "Lisboa", "2019"]);
  });

  it("change nothing on several datasets where they were left empty", () => {
    expect(filledIn({ credit: "", licence: "CC0", dated: undefined })).toEqual({
      licence: "CC0",
    });
    expect(filledIn({ dated: "" })).toEqual({ dated: "" }); // chosen: without a date
    expect(filledIn({ theme: undefined })).toEqual({});
    expect(filledIn({ theme: "" })).toEqual({ theme: "" }); // chosen from the list: none
    expect(filledIn({ theme: null })).toEqual({ theme: null }); // chosen: as recognised
  });
});

describe("saved searches", () => {
  const state = {
    ...nothing,
    text: "rios",
    place: placeOf(3, ["A"]),
    choices: { tag: ["to check"] },
    years: [1990, null] as [number | null, number | null],
    sort: "size" as const,
    descending: true,
    areaName: "Évora",
    area: { type: "circle", lon: 1, lat: 2, radius: 3 } as const,
  };
  const saved: SavedSearch = {
    id: 1,
    name: "S",
    query: { ...queryOf({ ...initial, ...state }) },
    view: { area_name: "Évora", follow: false, sort: "size", descending: true },
    trail: ["A"],
    datasets: 4,
  };

  it("come back as they were", () => {
    expect(searchOf(saved)).toEqual(state);
    expect(searchOf({ ...saved, query: null })).toBeNull();
  });
});

describe("recent changes", () => {
  it.each([
    ["tags", { add: ["x", "y"], remove: [], count: 2 }, "“x”, “y” put on 2 datasets."],
    ["tags", { add: [], remove: ["x"], count: 1 }, "“x” taken from 1 dataset."],
    ["repair", { count: 1000 }, "1,000 files were repaired."],
    ["map-renamed", { old: "A", new: "B" }, "The map “A” was renamed to “B”."],
    ["map-removed", { name: "A" }, "The map “A” was deleted."],
    ["map-removed", { name: "A", count: 3 }, "3 maps were deleted."],
    ["map-moved", { name: "A", count: 1, project: "P" }, "The map “A” is in “P” now."],
    ["map-moved", { name: "A", count: 2, project: null }, "2 maps taken out of the project."],
    ["source-moved", { name: "GIS", to: "E:\\GIS" }, "GIS is at E:\\GIS now."],
  ])("are told in words: %s", (what, detail, text) => {
    expect(sayStep({ what, detail })).toBe(text);
  });
});

describe("the reasons for a theme", () => {
  it("are said by the place where the words were found", () => {
    const because = [
      { where: "columns", word: "tmax" },
      { where: "name", word: "meteo" },
      { where: "columns", word: "precip" },
    ];
    expect(reasons(because)).toBe("“tmax”, “precip” among its attributes; “meteo” in the name");
  });

  it("are remembered in the list of changes", () => {
    const detail = { words: ["wmo", "meteo"], theme: "Climate" };
    expect(sayStep({ what: "theme-words", detail })).toBe("“wmo”, “meteo” now stands for Climate.");
    expect(sayStep({ what: "theme-words", detail: { words: ["rede"], theme: "" } })).toBe(
      "“rede” no longer stands for a theme.",
    );
  });
});
