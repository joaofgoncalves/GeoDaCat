import { describe, expect, it } from "vitest";
import type { Source } from "../api/client";
import { arrange, joined, type ListView, placeOf } from "./listView";

const source = (id: number, name: string, path: string, datasets = 0, scanned = "") =>
  ({
    id,
    name,
    path,
    datasets,
    last_scan: scanned ? { started_at: scanned } : null,
  }) as unknown as Source;

const all = [
  source(1, "Survey 10", "E:\\Survey 10", 5, "2026-01-02"),
  source(2, "survey 9", "D:\\GIS\\survey 9", 50, "2026-01-01"),
  source(3, "Archive", "\\\\NAS\\GIS\\Archive", 5),
];
const names = (view: Partial<ListView>) =>
  arrange(all, { paths: false, sort: "name", byPlace: false, ...view }).map((group) => [
    group.place,
    group.sources.map((one) => one.id),
  ]);

describe("list of sources", () => {
  it("sorts as people count, by what is shown", () => {
    expect(names({})).toEqual([[null, [3, 2, 1]]]);
    expect(names({ paths: true })).toEqual([[null, [3, 2, 1]]]);
    expect(names({ sort: "added" })).toEqual([[null, [3, 2, 1]]]);
    expect(names({ sort: "datasets" })).toEqual([[null, [2, 3, 1]]]);
    expect(names({ sort: "scanned" })).toEqual([[null, [1, 2, 3]]]);
  });

  it("puts them below their drive or share", () => {
    expect(names({ byPlace: true })).toEqual([
      ["\\\\NAS\\GIS", [3]],
      ["D:", [2]],
      ["E:", [1]],
    ]);
  });
});

describe("paths", () => {
  it("are written as in Windows", () => {
    expect(joined("D:\\GIS", "")).toBe("D:\\GIS");
    expect(joined("D:\\", "Old/Maps")).toBe("D:\\Old\\Maps");
    expect(joined("\\\\NAS\\GIS", "Old/a.tif")).toBe("\\\\NAS\\GIS\\Old\\a.tif");
  });

  it("begin with a drive or a share", () => {
    expect(placeOf("d:\\GIS\\x")).toBe("d:");
    expect(placeOf("\\\\NAS\\GIS\\x")).toBe("\\\\NAS\\GIS");
  });
});
