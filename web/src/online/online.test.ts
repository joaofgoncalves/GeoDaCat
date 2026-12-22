import { describe, expect, it } from "vitest";
import {
  changed,
  isShown,
  lay,
  MOST_SHOWN,
  moved,
  type ShownLayer,
  tilesOf,
  without,
} from "./shown";
import { fromField, momentsOf, shownTime, stepOf, stepped, toField } from "./times";

const three = ["a", "b", "c"].reduceRight<ShownLayer[]>((list, uid) => lay(list, uid, uid), []);
const order = (list: ShownLayer[]) => list.map((one) => one.uid).join("");

describe("layers on the map", () => {
  it("puts a new one on top, once, and not too many", () => {
    expect(order(three)).toBe("abc");
    expect(lay(three, "b", "b")).toBe(three);
    const many = Array.from({ length: 30 }, (_, i) => String(i));
    expect(many.reduce((list, uid) => lay(list, uid, uid), three)).toHaveLength(MOST_SHOWN);
  });
  it("changes places, but not beyond the ends", () => {
    expect(order(moved(three, "b", -1))).toBe("bac");
    expect(order(moved(three, "b", 1))).toBe("acb");
    expect(moved(three, "a", -1)).toBe(three);
    expect(moved(three, "c", 1)).toBe(three);
  });
  it("changes and removes one", () => {
    expect(changed(three, "b", { opacity: 0.5 })[1]?.opacity).toBe(0.5);
    expect(isShown(without(three, "b"), "b")).toBe(false);
  });
  it("asks for the look, the date and sharp pictures", () => {
    const layer = { uid: "u", style: "a b", time: "2026-12-20" };
    expect(tilesOf(layer, "http://x", true)).toBe(
      "http://x/api/online/layers/u/tiles/{z}/{x}/{y}?style=a+b&time=2026-12-20&size=512",
    );
    expect(tilesOf({ uid: "u", style: "", time: "" }, "", false)).not.toContain("?");
  });
});

describe("dates of a layer", () => {
  it("lists single dates with the newest first", () => {
    const found = momentsOf({ default: "2021", values: ["2020", "2021"] });
    expect(found).toEqual({ kind: "list", values: ["2021", "2020"] });
    expect(stepped(found, "2021", -1)).toBe("2020");
    expect(stepped(found, "2021", 1)).toBeNull();
  });
  it("goes through periods by their step", () => {
    const found = momentsOf({
      default: "2026-12-20",
      values: ["2019-01-01/2020-05-01/P1D", "2020-06-01/2026-12-20/P1D"],
    });
    expect(found).toMatchObject({ from: "2019-01-01", to: "2026-12-20", withClock: false });
    expect(stepped(found, "2024-02-28", 1)).toBe("2024-02-29");
    expect(stepped(found, "2026-12-20", 1)).toBeNull();
    expect(stepped(found, "2019-01-01", -1)).toBeNull();
  });
  it("keeps the clock where the service has one", () => {
    const found = momentsOf({
      default: "2026-12-20T10:10:00Z",
      values: ["2026-12-19T00:00:00Z/2026-12-20T10:10:00Z/PT10M"],
    });
    expect(found).toMatchObject({ withClock: true, step: { count: 10, unit: "minute" } });
    expect(stepped(found, "2026-12-20T10:10:00Z", -1)).toBe("2026-12-20T10:00:00Z");
    if (found.kind !== "period") throw new Error();
    expect(toField("2026-12-20T10:10:00Z", true)).toBe("2026-12-20T10:10");
    expect(fromField("2026-12-20T09:30", found)).toBe("2026-12-20T09:30:00Z");
    expect(shownTime("2026-12-20T10:10:00Z")).toBe("2026-12-20 10:10");
    expect(shownTime("2026-12-20T00:00:00Z")).toBe("2026-12-20");
  });
  it("understands steps, also strange ones", () => {
    expect(stepOf("P1M")).toEqual({ count: 1, unit: "month" });
    expect(stepOf("P1W")).toEqual({ count: 7, unit: "day" });
    expect(stepOf("P5Y")).toEqual({ count: 5, unit: "year" });
    expect(stepOf("PT1H")).toEqual({ count: 60, unit: "minute" });
    expect(stepOf("nonsense")).toEqual({ count: 1, unit: "day" });
    expect(stepOf(undefined)).toEqual({ count: 1, unit: "day" });
  });
});
