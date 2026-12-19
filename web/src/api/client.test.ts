import { describe, expect, it, vi } from "vitest";

vi.stubGlobal("window", { location: { origin: "http://127.0.0.1:8737" } });
const { explain, unwrap } = await import("./client");

describe("unwrap", () => {
  it("returns the data, also when there is none to return", async () => {
    expect(await unwrap(Promise.resolve({ data: 3 }))).toBe(3);
    expect(await unwrap(Promise.resolve({ data: undefined }))).toBeUndefined();
  });

  it("passes on the server's explanation", async () => {
    const refused = Promise.resolve({ error: { detail: "Folder not found." } });
    await expect(unwrap(refused)).rejects.toThrow("Folder not found.");
  });

  it("has words for anything else", () => {
    expect(explain("")).toContain("does not understand");
    expect(explain({ detail: [1] })).toContain("does not understand");
  });
});
