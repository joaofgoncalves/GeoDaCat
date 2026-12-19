import { describe, expect, it } from "vitest";
import { when } from "../i18n/en";
import { summary } from "./history";

const run = (counts: Record<string, number>, outcome: string | null = "complete") => ({
  counts,
  outcome,
  finished_at: outcome ? "2026-05-06T09:00:00Z" : null,
  unlisted: 0,
});

describe("summary of a scan", () => {
  it("names what happened, not what stayed the same", () => {
    expect(summary(run({ unchanged: 900 }))).toBe("No changes");
    expect(summary(run({ new: 1200, moved: 1, missing: 2, unchanged: 3 }))).toBe(
      "1,200 new, 1 moved, 2 missing",
    );
  });

  it("explains runs without a result", () => {
    expect(summary(run({}, "offline"))).toBe("Not reachable, nothing changed");
    expect(summary(run({}, null))).toBe("Looking for files…");
  });

  it("does not hide folders that could not be opened", () => {
    expect(summary({ ...run({ new: 1 }, "partial"), unlisted: 2 })).toBe(
      "1 new, 2 folders could not be opened",
    );
  });
});

describe("dates", () => {
  const now = new Date(2026, 4, 6, 12, 0);
  it("are said as people say them", () => {
    const at = (day: number) => new Date(2026, 4, day, 3, 5).toISOString();
    expect(when(at(6), now)).toBe("today at 03:05");
    expect(when(at(7), now)).toBe("tomorrow at 03:05");
    expect(when(at(5), now)).toBe("yesterday at 03:05");
    expect(when(at(20), now)).toBe("20 May 2026, 03:05");
  });
});
