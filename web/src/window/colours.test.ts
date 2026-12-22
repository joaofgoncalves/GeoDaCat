import { expect, test } from "vitest";
import { hex, over, read } from "./colours";

test("the window gets the colour that one sees, also when a dialog dims the page", () => {
  const white = read("rgb(255, 255, 255)");
  const shade = read("rgba(27, 37, 48, 0.35)");
  if (!white || !shade) throw new Error("not read");
  expect(hex(white)).toBe("#ffffff");
  expect(hex(over(shade, white))).toBe("#afb3b7");
  expect(read("rgb(27 37 48 / 0.35)")).toEqual(shade);
  expect(read("transparent")).toBeNull();
});
