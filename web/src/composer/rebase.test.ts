import { describe, expect, it } from "vitest";
import { rebase } from "./rebase";

const base = {
  page: { width: 297, margin: 10 },
  layers: [
    { id: "a", opacity: 1, style: { colour: "red", width: 1 } },
    { id: "b", opacity: 1, style: { colour: "blue", width: 1 } },
  ],
  frames: [{ id: "main", scale: 1000, centre: [1, 2], notes: [] as { id: string }[] }],
};
type Doc = typeof base;
const ids = (doc: Doc) => doc.layers.map((layer) => layer.id);
const change = (edit: (doc: Doc) => unknown) => {
  const doc = structuredClone(base);
  edit(doc);
  return doc;
};
const layer = (id: string) => ({ id, opacity: 1, style: { colour: "grey", width: 1 } });

describe("a late answer", () => {
  it("is taken as it is when nothing happened meanwhile", () => {
    const next = change((doc) => {
      doc.page.width = 210;
    });
    expect(rebase(base, next, base)).toBe(next);
    expect(rebase(base, base, next)).toBe(next);
  });

  it("keeps what was changed elsewhere meanwhile", () => {
    // Fit to layers, and an inset that was added before its answer.
    const next = change((doc) =>
      Object.assign(doc.frames[0] as object, { scale: 500, centre: [3, 4] }),
    );
    const now = change((doc) => {
      doc.frames.push({ id: "inset1", scale: 300, centre: [1, 2], notes: [] });
      doc.layers.shift();
    });
    const both = rebase(base, next, now);
    expect(both.frames).toMatchObject([
      { id: "main", scale: 500, centre: [3, 4] },
      { id: "inset1" },
    ]);
    expect(ids(both)).toEqual(["b"]);
  });

  it("changes one setting of a layer and leaves the others", () => {
    const next = change((doc) => {
      (doc.layers[0] as Doc["layers"][0]).style.colour = "green";
    });
    const now = change((doc) => {
      (doc.layers[0] as Doc["layers"][0]).style.width = 3;
      (doc.layers[0] as Doc["layers"][0]).opacity = 0.5;
    });
    expect(rebase(base, next, now).layers[0]).toEqual({
      id: "a",
      opacity: 0.5,
      style: { colour: "green", width: 3 },
    });
  });

  it("wins where both changed the same", () => {
    const next = change((doc) => {
      doc.page.width = 210;
    });
    const now = change((doc) => {
      doc.page.width = 420;
    });
    expect(rebase(base, next, now).page.width).toBe(210);
  });

  it("adds layers where they belong, whatever was moved or removed", () => {
    const next = change((doc) => doc.layers.unshift(layer("new")));
    expect(
      ids(
        rebase(
          base,
          next,
          change((doc) => doc.layers.reverse()),
        ),
      ),
    ).toEqual(["new", "b", "a"]);
    expect(
      ids(
        rebase(
          base,
          next,
          change((doc) => doc.layers.pop()),
        ),
      ),
    ).toEqual(["new", "a"]);
    const removed = change((doc) => doc.layers.shift());
    const added = change((doc) => doc.layers.push(layer("mine")));
    expect(ids(rebase(base, removed, added))).toEqual(["b", "mine"]);
  });
});
