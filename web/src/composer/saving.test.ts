import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { Problem } from "../api/problem";
import { type Kept, QUIET, Saver } from "./saving";

type Doc = Record<string, number>;

function desk() {
  const server: Kept<Doc> = { revision: 1, document: { a: 0, b: 0 } };
  const seen = { states: [] as string[], problems: [] as string[], doc: server.document };
  const faults: Error[] = [];
  let slow: Promise<void> | null = null;
  const saver: Saver<Doc> = new Saver(
    { ...server },
    {
      save: async (revision, document) => {
        if (slow) await slow;
        const fault = faults.shift();
        if (fault) throw fault;
        if (revision !== server.revision) throw new Problem("Changed elsewhere", 409);
        server.document = document;
        server.revision += 1;
        return { revision: server.revision };
      },
      load: async () => ({ ...server }),
      onState: (state) => seen.states.push(state),
      onProblem: (problem) => seen.problems.push(problem.message),
      onOther: (base, now) => {
        for (const key of Object.keys(now))
          if (now[key] !== base[key]) seen.doc = { ...seen.doc, [key]: now[key] ?? 0 };
      },
      onSaved: () => {},
    },
  );
  const change = (part: Doc) => {
    seen.doc = { ...seen.doc, ...part };
    saver.want(seen.doc);
  };
  const wait = (until: Promise<void> | null) => {
    slow = until;
  };
  return { server, seen, faults, saver, change, wait };
}

describe("saving a map", () => {
  beforeEach(() => {
    vi.useFakeTimers();
  });
  afterEach(() => {
    vi.useRealTimers();
  });

  it("happens by itself, a moment after the last change", async () => {
    const { server, seen, change, saver } = desk();
    change({ a: 1 });
    await vi.advanceTimersByTimeAsync(QUIET - 10);
    change({ a: 2 });
    await vi.advanceTimersByTimeAsync(QUIET - 10);
    expect(server.revision).toBe(1);
    expect(saver.isOpen).toBe(true);
    await vi.advanceTimersByTimeAsync(20);
    expect(server).toEqual({ revision: 2, document: { a: 2, b: 0 } });
    expect(seen.states.at(-1)).toBe("saved");
    expect(saver.isOpen).toBe(false);
  });

  it("goes on trying when the server is away, and says so once", async () => {
    const { server, seen, faults, change } = desk();
    faults.push(new Problem("Away", 0), new Problem("Broken", 500), new Problem("Away", 0));
    change({ a: 1 });
    await vi.advanceTimersByTimeAsync(QUIET + 1);
    expect(seen.states.at(-1)).toBe("unsaved");
    expect(seen.doc).toEqual({ a: 1, b: 0 });
    await vi.advanceTimersByTimeAsync(20_000);
    expect(server.document).toEqual({ a: 1, b: 0 });
    expect(seen.problems).toEqual(["Away"]);
    expect(seen.states.at(-1)).toBe("saved");
  });

  it("does not repeat what the server refuses", async () => {
    const { server, seen, faults, change } = desk();
    faults.push(new Problem("This map has too much in it to be saved.", 400));
    change({ a: 1 });
    await vi.advanceTimersByTimeAsync(100_000);
    expect(server.revision).toBe(1);
    expect(seen.problems).toHaveLength(1);
    change({ a: 2 });
    await vi.advanceTimersByTimeAsync(QUIET + 1);
    expect(server.document).toEqual({ a: 2, b: 0 });
  });

  it("is one at a time, and what changed meanwhile comes next", async () => {
    const { server, change, saver, wait } = desk();
    let go = () => {};
    wait(
      new Promise((done) => {
        go = done;
      }),
    );
    change({ a: 1 });
    const first = saver.now();
    change({ a: 2 });
    expect(saver.now()).toBe(first);
    go();
    wait(null);
    expect(await first).toBe(true);
    expect(server).toEqual({ revision: 3, document: { a: 2, b: 0 } });
  });

  it("brings the changes of two windows together", async () => {
    const { server, seen, change, saver } = desk();
    server.document = { a: 0, b: 7 };
    server.revision = 5;
    change({ a: 1 });
    expect(await saver.now()).toBe(true);
    expect(server).toEqual({ revision: 6, document: { a: 1, b: 7 } });
    expect(seen.doc).toEqual({ a: 1, b: 7 });
    expect(seen.problems).toEqual([]);

    change({ a: 3 });
    saver.heard({ revision: 7, document: { a: 1, b: 8 } });
    expect(seen.doc).toEqual({ a: 3, b: 8 });
    server.document = { a: 1, b: 8 };
    server.revision = 7;
    expect(await saver.now()).toBe(true);
    expect(server.document).toEqual({ a: 3, b: 8 });
  });
});
