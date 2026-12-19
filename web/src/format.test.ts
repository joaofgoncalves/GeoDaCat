import { describe, expect, it } from "vitest";
import type { Item } from "./api/client";
import { content, extent, fileSize, length } from "./format";

const item = (part: Partial<Item>) => part as Item;

describe("content", () => {
  it("describes rasters by size and bands", () => {
    const raster = { kind: "raster", width: 12000, height: 800 } as const;
    expect(content(item({ ...raster, band_count: 1 }))).toBe("12,000 × 800 px");
    expect(content(item({ ...raster, band_count: 3 }))).toBe("12,000 × 800 px, 3 bands");
  });

  it("counts shapes by their everyday name", () => {
    const vector = { kind: "vector", feature_count: 2 } as const;
    expect(content(item({ ...vector, geometry_type: "Multi Polygon Z" }))).toBe("2 polygons");
    expect(content(item({ ...vector, geometry_type: "Line String", feature_count: 1 }))).toBe(
      "1 line",
    );
    expect(content(item({ ...vector, geometry_type: "Mixed" }))).toBe("2 features");
    expect(content(item({ ...vector, geometry_type: "Point", feature_count: null }))).toBe(
      "points",
    );
  });
});

describe("units", () => {
  it("shortens file sizes", () => {
    expect([0, 999, 1500, 25_400_000, 3_100_000_000].map(fileSize)).toEqual([
      "0 B",
      "999 B",
      "1.5 KB",
      "25 MB",
      "3.1 GB",
    ]);
  });

  it("chooses a fitting length", () => {
    expect([0.25, 25, 927.66, 111_000].map(length)).toEqual(["25 cm", "25 m", "928 m", "111 km"]);
  });

  it("names the hemispheres", () => {
    expect(extent([-9.5, 38.6, -9.2, 39])).toBe("9.50° W to 9.20° W, 38.60° N to 39.00° N");
    expect(extent(null)).toBe("");
  });
});
