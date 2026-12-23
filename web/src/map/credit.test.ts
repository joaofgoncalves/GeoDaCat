import { expect, test } from "vitest";
import { asText } from "./credit";

test("a credit is shown as it is written, never as a link or a picture", () => {
  expect(asText("<a href=\"https://x.example\">Free & 'open'</a>")).not.toMatch(/[<>"']/);
  expect(asText("Office of Inventions & sons")).toBe("Office of Inventions &#38; sons");
  expect(asText("&".repeat(400))).toBe("&#38;".repeat(300)); // never cut inside a sign
});
