import { describe, expect, test } from "vitest";
import { firstDay, lastDay, later, laterMonth, readDate, today, weeksOf, writeDate } from "./dates";

describe("dates as people write them", () => {
  test.each([
    ["2005", "2005"],
    ["03/2005", "2005-03"],
    ["3.2005", "2005-03"],
    ["2005-3", "2005-03"],
    ["14/03/2005", "2005-03-14"],
    ["14.3.2005", "2005-03-14"],
    [" 14 - 3 - 2005 ", "2005-03-14"],
    ["2005-03-14", "2005-03-14"],
    ["29/02/2024", "2024-02-29"],
  ])("%s", (typed, iso) => expect(readDate(typed)).toBe(iso));

  test.each([
    "",
    "31/02/2005",
    "29/02/2023",
    "13/2005",
    "00/2005",
    "03/14/2005",
    "14/03/05",
    "1/1/0",
    "soon",
  ])("%s is no date", (typed) => expect(readDate(typed)).toBeNull());

  test("are written with the day first", () => {
    expect(["2005", "2005-03", "2005-03-14"].map(writeDate)).toEqual([
      "2005",
      "03/2005",
      "14/03/2005",
    ]);
  });

  test("have a first and a last day", () => {
    expect([firstDay("2005"), lastDay("2005")]).toEqual(["2005-01-01", "2005-12-31"]);
    expect([firstDay("2024-02"), lastDay("2024-02")]).toEqual(["2024-02-01", "2024-02-29"]);
    expect(lastDay("2005-03-14")).toBe("2005-03-14");
  });
});

describe("the calendar", () => {
  test("begins its weeks on Monday", () => {
    const weeks = weeksOf("2026-02"); // begins on a Sunday
    expect(weeks).toHaveLength(5);
    expect(weeks[0]).toEqual([null, null, null, null, null, null, "2026-02-01"]);
    expect(weeks[4]?.slice(4)).toEqual(["2026-02-27", "2026-02-28", null]);
  });

  test("walks over the ends of months and years", () => {
    expect(later("2023-12-31", 1)).toBe("2024-01-01");
    expect(later("2024-03-01", -1)).toBe("2024-02-29");
    expect(laterMonth("2024-01-31", 1)).toBe("2024-02-29");
    expect(laterMonth("2024-01-15", -1)).toBe("2023-12-15");
    expect(laterMonth("2024-02-29", 12)).toBe("2025-02-28");
  });

  test("knows today by the clock of the user", () => {
    expect(today(new Date(2026, 11, 22, 0, 30))).toBe("2026-12-22");
    expect(today(new Date(2026, 11, 22, 23, 30))).toBe("2026-12-22");
  });
});
