import { expect, test } from "vitest";
import { computerOf, isComputer, NETWORK, pathOfComputer } from "./networkPath";

test("computers are told from their folders", () => {
  expect([NETWORK, "\\\\NAS", "\\\\NAS\\", "\\\\NAS\\GIS", "D:\\"].map(isComputer)).toEqual([
    false,
    true,
    true,
    false,
    false,
  ]);
  expect(computerOf("\\\\NAS\\GIS\\Maps")).toBe("NAS");
});

test("a computer can be typed in many ways", () => {
  expect(pathOfComputer(" NAS ")).toBe("\\\\NAS");
  expect(pathOfComputer("\\\\NAS\\GIS\\")).toBe("\\\\NAS\\GIS");
  expect(pathOfComputer("smb://nas.local/gis")).toBe("\\\\nas.local\\gis");
  expect(pathOfComputer("192.168.1.10")).toBe("\\\\192.168.1.10");
  expect(pathOfComputer(" \\\\ ")).toBe("");
});
