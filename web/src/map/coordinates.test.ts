import { expect, it } from "vitest";
import { coordinates } from "./coordinates";

it("coordinates in both forms", () => {
  const lisbon = { lng: -9.14, lat: 38.7125 };
  expect(coordinates(lisbon, false)).toBe("38.71250° N, 9.14000° W");
  expect(coordinates(lisbon, true)).toBe("38° 42′ 45.0″ N, 9° 08′ 24.0″ W");
  expect(coordinates({ lng: 10, lat: -0.9999999 }, true)).toBe("1° 00′ 00.0″ S, 10° 00′ 00.0″ E");
});
