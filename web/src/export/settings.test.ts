import { describe, expect, it } from "vitest";
import {
  convert,
  type ExportSettings,
  exportUrl,
  fileNames,
  isPossible,
  pixels,
  sides,
  standard,
} from "./settings";

const settings = (part: Partial<ExportSettings>): ExportSettings => ({ ...standard, ...part });

describe("picture size", () => {
  it("follows from centimetres or inches and the resolution", () => {
    expect(pixels(settings({ unit: "px", size: 1234 }))).toBe(1234);
    expect(pixels(settings({ unit: "cm", size: 16, dpi: 300 }))).toBe(1890);
    expect(pixels(settings({ unit: "in", size: 4, dpi: 150 }))).toBe(600);
  });

  it("stays the same when only the unit changes", () => {
    const inches = convert(settings({ size: 3000, dpi: 300 }), "in");
    expect(inches.size).toBe(10);
    expect(convert(convert(inches, "cm"), "px").size).toBe(3000);
  });

  it("keeps the shape of the picture", () => {
    expect(sides(settings({ size: 1000 }), 2)).toEqual([1000, 500]);
    expect(sides(settings({ size: 1000 }), 0.25)).toEqual([250, 1000]);
  });

  it("has limits", () => {
    expect(isPossible(settings({ size: 6000 }))).toBe(true);
    expect(isPossible(settings({ size: 6001 }))).toBe(false);
    expect(isPossible(settings({ unit: "cm", size: 100, dpi: 300 }))).toBe(false);
    expect(isPossible(settings({ size: Number.NaN }))).toBe(false);
  });
});

describe("files", () => {
  it("asks for transparency only where the format has it", () => {
    expect(exportUrl("a", settings({ format: "jpeg", transparent: true }))).toContain(
      "transparent=false",
    );
    expect(exportUrl("a", settings({ transparent: true }))).toContain("transparent=true");
  });

  it("gives every file a name of its own that Windows accepts", () => {
    expect(fileNames(["Roads", "roads", "a:b/c", ""], "jpeg")).toEqual([
      "Roads.jpg",
      "roads (2).jpg",
      "a_b_c.jpg",
      "dataset.jpg",
    ]);
  });
});
