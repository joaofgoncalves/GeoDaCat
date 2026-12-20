import { describe, expect, it } from "vitest";
import type { ImageView, Statistics } from "../api/client";
import { alike, rangesOf, type Style, shortNumber } from "./image";

const channel = (low: number, high: number) => ({
  low,
  high,
  first: low,
  last: high,
  min: low - 1,
  max: high + 1,
  mean: 0,
  deviation: 1,
  counts: [],
});
const found: Statistics = { channels: [channel(0, 5), channel(2, 9)], classes: [] };

describe("ranges", () => {
  it("follow each band, all of them, or everything there is", () => {
    expect(rangesOf(found, "each")).toEqual([
      [0, 5],
      [2, 9],
    ]);
    expect(rangesOf(found, "same")).toEqual([
      [0, 9],
      [0, 9],
    ]);
    expect(rangesOf(found, "full")).toEqual([
      [-1, 6],
      [1, 10],
    ]);
  });

  it("stay the same for an index, so that dates can be compared", () => {
    const one = { ...found, channels: [channel(0.1, 0.2)] };
    expect(rangesOf(one, "each", [-0.1, 0.9])).toEqual([[-0.1, 0.9]]);
  });
});

describe("the same look at another raster", () => {
  const view = (meanings: string[], looks: ImageView["looks"] = []): ImageView => ({
    bands: meanings.map((meaning, i) => ({
      number: i + 1,
      name: `B${i}`,
      meaning,
      unit: null,
      wavelength: null,
    })),
    looks,
    ramps: {},
    bounds: [],
    min_zoom: 0,
    max_zoom: 1,
  });
  const style: Style = {
    look: "custom",
    bands: [3, 2, 1],
    index: false,
    ramp: "values",
    mode: "plain",
    ranges: [
      [0, 1],
      [0, 1],
      [0, 1],
    ],
  };

  it("uses the bands with the same meaning", () => {
    const other = alike(
      style,
      view(["blue", "green", "nir"]),
      view(["nir", "red", "green", "blue"]),
    );
    expect(other?.bands).toEqual([1, 3, 4]);
  });

  it("is refused when a band is missing", () => {
    expect(alike(style, view(["blue", "green", "nir"]), view(["red", "green", "blue"]))).toBeNull();
    expect(alike({ ...style, look: "ndvi" }, view([]), view([]))).toBeNull();
  });
});

it("numbers keep the digits that matter", () => {
  expect([0.031249, 1540.4, 0.00000021, 0, -3].map(shortNumber)).toEqual([
    "0.03125",
    "1,540",
    "2.10e-7",
    "0",
    "-3",
  ]);
});
