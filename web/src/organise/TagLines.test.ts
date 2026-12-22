import { expect, test } from "vitest";
import { adding, forgetting, NO_PLAN, removing } from "./TagLines";

test("the last word about a tag counts, whatever its capitals", () => {
  const given = adding(NO_PLAN, ["Floods", "2024"]);
  expect(given).toEqual({ add: ["Floods", "2024"], remove: [] });
  expect(adding(given, ["floods"]).add).toEqual(["2024", "floods"]);
  const taken = removing(given, "FLOODS", true);
  expect(taken).toEqual({ add: ["2024"], remove: ["FLOODS"] });
  expect(adding(taken, ["Floods"])).toEqual({ add: ["2024", "Floods"], remove: [] });
  expect(removing(given, "2024", false)).toEqual({ add: ["Floods"], remove: [] });
  expect(forgetting(taken, "floods")).toEqual({ add: ["2024"], remove: [] });
});
