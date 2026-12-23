import type { Map as MapLibre, MapSourceDataEvent, Tile } from "maplibre-gl";
import { pauseAfter } from "../online/again";

/** "missing": there are holes in what is in view. "asking": we are trying to fill them. */
export type Gaps = "none" | "missing" | "asking";

export interface Asking {
  /** For somebody who does not want to wait. */
  now: () => void;
  stop: () => void;
}

/**
 * Asks again for pictures that did not come. MapLibre does not: a hole stays as long as its place
 * is in view, also when the service has long been back.
 *
 * One picture is tried first, so that a service that is down gets one question and not twenty.
 * When it comes, all of the view is loaded again; what was there comes from the browser's memory.
 * Do not call `refreshTiles` with single tiles instead: it takes a picture that never came for one
 * that can be drawn, and then drawing fails (MapLibre 6.23).
 */
export function askAgain(
  map: MapLibre,
  source: string,
  address: string,
  onChange: (gaps: Gaps) => void = () => {},
): Asking {
  const missing = new Map<string, Tile>(); // the one that was tried last is at the end
  let tries = 0;
  let timer = 0;
  let isAsking = false;
  let hasEnded = false;

  const tell = () => onChange(missing.size === 0 ? "none" : isAsking ? "asking" : "missing");

  const plan = () => {
    window.clearTimeout(timer);
    timer = missing.size > 0 ? window.setTimeout(attempt, pauseAfter(tries)) : 0;
  };

  /** Forgets what has come, and what is no longer in view. */
  const tidy = () => {
    if (missing.size === 0) return;
    for (const [key, tile] of missing) {
      if (tile.uses === 0 || tile.state === "loaded") missing.delete(key);
    }
    if (missing.size === 0) {
      tries = 0;
      plan();
    }
    tell();
  };

  const attempt = async () => {
    tidy();
    const [first] = missing;
    if (!first || isAsking) return;
    if (document.hidden) return plan(); // nobody is looking
    const [key, tile] = first;
    missing.delete(key);
    missing.set(key, tile); // one picture may fail for ever, so the next time it is another one
    isAsking = true;
    tries += 1;
    tell();
    const { z, x, y } = tile.tileID.canonical;
    const hasCome = await arrives(filled(address, z, x, y));
    isAsking = false;
    if (hasEnded) return;
    if (hasCome && map.getSource(source)) map.refreshTiles(source);
    plan();
    tell();
  };

  const failed = (event: object) => {
    if (!("sourceId" in event) || event.sourceId !== source || !("tile" in event)) return;
    const tile = event.tile as Tile;
    missing.set(tile.tileID.key, tile); // a place may have got a new one since the last time
    if (!timer && !isAsking) plan();
    tell();
  };
  const came = (event: MapSourceDataEvent) => {
    if (event.sourceId === source && event.tile) tidy();
  };
  map.on("error", failed);
  map.on("sourcedata", came);
  map.on("idle", tidy);
  return {
    now: () => {
      tries = 0;
      void attempt();
    },
    stop: () => {
      hasEnded = true;
      window.clearTimeout(timer);
      map.off("error", failed);
      map.off("sourcedata", came);
      map.off("idle", tidy);
    },
  };
}

export const filled = (address: string, z: number, x: number, y: number) =>
  address.replace("{z}", String(z)).replace("{x}", String(x)).replace("{y}", String(y));

async function arrives(address: string): Promise<boolean> {
  try {
    const answer = await fetch(address);
    await answer.arrayBuffer(); // only then the browser keeps it
    return answer.ok;
  } catch {
    return false;
  }
}
