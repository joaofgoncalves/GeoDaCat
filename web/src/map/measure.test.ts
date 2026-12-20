import { expect, it, vi } from "vitest";

vi.stubGlobal("window", { location: { origin: "http://127.0.0.1" } });
const { areaText, lineLength, ringArea } = await import("./measure");

it("lengths and areas on the globe", () => {
  const degree = lineLength([
    [0, 0],
    [1, 0],
  ]);
  expect(degree / 111_195).toBeCloseTo(1, 3);
  const square = ringArea([
    [0, 0],
    [1, 0],
    [1, 1],
    [0, 1],
  ]);
  expect(square / 1.2364e10).toBeCloseTo(1, 3);
  // The same in the other direction, and at 60 degrees half as wide.
  const north = ringArea([
    [0, 60],
    [0, 61],
    [1, 61],
    [1, 60],
  ]);
  expect(north / square).toBeCloseTo(0.492, 2);
  expect(
    ringArea([
      [0, 0],
      [1, 1],
    ]),
  ).toBe(0);
});

it("areas in units that people use", () => {
  expect([950, 25_000, 3_456_789].map(areaText)).toEqual(["950 m²", "2.5 ha", "3.457 km²"]);
});
