import { describe, expect, it } from "vitest";
import {
  convert,
  draftUrl,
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

  it("asks for a title only while it is switched on", () => {
    const query = (address: string) => new URLSearchParams(address.split("?")[1]);
    const on = settings({ title: true, scaleBar: true });
    expect(query(exportUrl("a", on, " Rios & ribeiras ")).get("title")).toBe("Rios & ribeiras");
    expect(query(exportUrl("a", settings({}), "Rios")).get("title")).toBe("");
    expect(query(exportUrl("a", on)).get("scale_bar")).toBe("true");
  });

  it("makes a small draft whatever was chosen, also while a number is being typed", () => {
    const typing = settings({
      format: "jpeg",
      transparent: true,
      size: Number.NaN,
      dpi: Number.NaN,
    });
    const address = draftUrl("a", typing, "");
    expect(address).toContain("size=900&format=png");
    expect(address).toContain("transparent=false");
    expect(address).toMatch(/draft=true$/);
    expect(address).not.toContain("look=");
    expect(draftUrl("a", typing, "", "heights")).toContain("look=heights");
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
