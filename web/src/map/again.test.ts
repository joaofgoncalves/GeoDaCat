import type { Map as MapLibre } from "maplibre-gl";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { pauseAfter } from "../online/again";
import { askAgain, filled, type Gaps } from "./again";

const ADDRESS = "http://here/tiles/{z}/{x}/{y}?size=256";

/** As much of a map as is needed: pictures in view, and a service that answers or not. */
function desk() {
  const heard = new Map<string, Set<(event: object) => void>>();
  const service = { broken: new Set<number>(), down: false, asked: [] as string[] };
  const tiles = [0, 1, 2].map((x) => ({
    uses: 1,
    state: "loading",
    tileID: { key: `k${x}`, canonical: { z: 5, x, y: 7 } },
  }));
  const fire = (name: string, event: object = {}) => {
    for (const one of heard.get(name) ?? []) one(event);
  };
  const answers = (x: number) => !service.down && !service.broken.has(x);
  const map = {
    on: (name: string, one: (event: object) => void) =>
      heard.set(name, (heard.get(name) ?? new Set()).add(one)),
    off: (name: string, one: (event: object) => void) => heard.get(name)?.delete(one),
    getSource: () => ({}),
    refreshTiles: vi.fn((_source: string, single?: object[]) => {
      expect(single).toBeUndefined(); // MapLibre could not draw then
      load();
    }),
  };
  const load = () => {
    for (const tile of tiles) {
      tile.state = answers(tile.tileID.canonical.x) ? "loaded" : "errored";
      if (tile.state === "errored") fire("error", { sourceId: "web", tile });
      else fire("sourcedata", { sourceId: "web", tile });
    }
    fire("idle");
  };
  vi.stubGlobal("fetch", async (address: string) => {
    service.asked.push(address);
    const ok = answers(Number(address.split("/")[5]));
    return { ok, arrayBuffer: async () => new ArrayBuffer(0) };
  });
  const said: Gaps[] = [];
  const again = askAgain(map as unknown as MapLibre, "web", ADDRESS, (gaps) => said.push(gaps));
  return { service, tiles, map, load, fire, again, said, heard };
}

beforeEach(() => {
  vi.useFakeTimers();
  vi.stubGlobal("window", globalThis);
  vi.stubGlobal("document", { hidden: false });
});
afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

const wait = (tries: number) => vi.advanceTimersByTimeAsync(pauseAfter(tries));

it("asks for one picture, and loads the view when it comes", async () => {
  const { service, map, load, said } = desk();
  service.down = true;
  load();
  expect(said.at(-1)).toBe("missing");
  await wait(0);
  expect(service.asked).toEqual([filled(ADDRESS, 5, 0, 7)]);
  expect(map.refreshTiles).not.toHaveBeenCalled();
  service.down = false;
  await wait(1);
  expect(service.asked).toHaveLength(2);
  expect(map.refreshTiles).toHaveBeenCalledOnce();
  expect(said.at(-1)).toBe("none");
  await vi.advanceTimersByTimeAsync(10 * pauseAfter(9));
  expect(service.asked).toHaveLength(2);
});

it("asks a service that stays down ever more seldom", async () => {
  const { service, load } = desk();
  service.down = true;
  load();
  await vi.advanceTimersByTimeAsync(24 * 3600 * 1000);
  expect(service.asked.length).toBeGreaterThan(40);
  expect(service.asked.length).toBeLessThan(55); // twice an hour in the end
});

it("is not held up by one picture that never comes", async () => {
  const { service, tiles, load, said } = desk();
  service.down = true;
  load();
  service.down = false;
  service.broken.add(0);
  await wait(0); // tries the broken one
  expect(tiles[1]?.state).toBe("errored");
  await wait(1);
  expect(tiles.map((one) => one.state)).toEqual(["errored", "loaded", "loaded"]);
  expect(said.at(-1)).toBe("missing");
});

it("forgets holes that are out of view, and rests while nobody looks", async () => {
  const { service, tiles, load, fire, said } = desk();
  service.down = true;
  load();
  vi.stubGlobal("document", { hidden: true });
  await wait(0);
  expect(service.asked).toEqual([]);
  vi.stubGlobal("document", { hidden: false });
  for (const tile of tiles) tile.uses = 0;
  fire("idle");
  expect(said.at(-1)).toBe("none");
  await wait(4);
  expect(service.asked).toEqual([]);
});

it("knows a hole again after the map was moved away and back at once", async () => {
  const { service, tiles, load, said } = desk();
  service.down = true;
  load();
  // The place gets a new picture before the map has come to rest.
  for (const [i, tile] of tiles.entries()) {
    tile.uses = 0;
    tiles[i] = { ...tile, uses: 1 };
  }
  load();
  expect(said.at(-1)).toBe("missing");
  service.down = false;
  await wait(0);
  expect(service.asked).toHaveLength(1);
  expect(said.at(-1)).toBe("none");
});

it("asks at once when somebody wants it, and stops with the layer", async () => {
  const { service, load, again, said, heard } = desk();
  service.down = true;
  load();
  again.now();
  expect(said.at(-1)).toBe("asking");
  await vi.advanceTimersByTimeAsync(1);
  expect(service.asked).toHaveLength(1);
  expect(said.at(-1)).toBe("missing");
  again.stop();
  await wait(4);
  expect(service.asked).toHaveLength(1);
  expect([...heard.values()].every((one) => one.size === 0)).toBe(true);
});
