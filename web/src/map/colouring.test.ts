import { expect, it } from "vitest";
import { colouring } from "./colouring";

const base = { rows: 100, empty: 0, mean: null, partial: false, low: null, high: null };

it("numbers with many values get a scale", () => {
  const found = colouring({ ...base, low: 0, high: 50, distinct: 40, top: [] }, "number", false);
  expect(found.ramp).toMatchObject({ low: 0, high: 50 });
  expect(found.classes).toEqual([]);
});

it("few values get a colour each, and the rest one together", () => {
  const top = Array.from({ length: 10 }, (_, i) => ({ value: `c${i}`, count: 10 - i }));
  const found = colouring({ ...base, distinct: 10, top }, "text", true);
  expect(found.ramp).toBeNull();
  expect(found.classes).toHaveLength(8);
  expect(found.classes.at(-1)).toMatchObject({ label: "Others", count: 100 - 49 });
  expect(new Set(found.classes.map((c) => c.colour)).size).toBe(8);
});

it("without a field, or without values, there is one colour", () => {
  expect(colouring(undefined, undefined, false).expression).toBe("#2f66cf");
  expect(colouring({ ...base, distinct: 0, top: [] }, "text", false).classes).toEqual([]);
});
