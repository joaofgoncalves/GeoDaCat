import { stored } from "../ui/stored";

/** A layer of a web service that lies on the map of the catalogue. The first one is on top. */
export interface ShownLayer {
  uid: string;
  name: string;
  visible: boolean;
  opacity: number; // 0 to 1
  style: string;
  time: string;
}

export interface OwnBackground {
  uid: string;
  name: string;
  credit: string;
  style: string;
  time: string;
}

export const MOST_SHOWN = 12;
export const shownLayers = stored<ShownLayer[]>("geodacat.webLayers", []);
export const ownBackgrounds = stored<OwnBackground[]>("geodacat.ownBackgrounds", []);

export const lay = (list: ShownLayer[], uid: string, name: string): ShownLayer[] =>
  list.some((one) => one.uid === uid)
    ? list
    : [{ uid, name, visible: true, opacity: 1, style: "", time: "" }, ...list].slice(0, MOST_SHOWN);

export const without = (list: ShownLayer[], uid: string) => list.filter((one) => one.uid !== uid);

export const changed = (list: ShownLayer[], uid: string, change: Partial<ShownLayer>) =>
  list.map((one) => (one.uid === uid ? { ...one, ...change } : one));

/** One place up (-1) or down (1). */
export function moved(list: ShownLayer[], uid: string, by: -1 | 1): ShownLayer[] {
  const from = list.findIndex((one) => one.uid === uid);
  const to = from + by;
  const [one, other] = [list[from], list[to]];
  if (!one || !other) return list;
  return list.with(from, other).with(to, one);
}

export const isShown = (list: ShownLayer[], uid: string) => list.some((one) => one.uid === uid);

/** On or off the map, wherever its eye is. */
export function toggle(uid: string, name: string) {
  const list = shownLayers.get();
  shownLayers.set(isShown(list, uid) ? without(list, uid) : lay(list, uid, name));
}

/** The address of the tiles of a layer. Sharp screens get twice the pixels. */
export function tilesOf(
  { uid, style, time }: Pick<ShownLayer, "uid" | "style" | "time">,
  origin: string,
  isSharp: boolean,
): string {
  const asked = new URLSearchParams();
  if (style) asked.set("style", style);
  if (time) asked.set("time", time);
  if (isSharp) asked.set("size", "512");
  const query = asked.size > 0 ? `?${asked}` : "";
  return `${origin}/api/online/layers/${uid}/tiles/{z}/{x}/{y}${query}`;
}

/** How many times smaller than the ground the map is, as services count it. */
export const scaleAt = (zoom: number) => 279_541_132 / 2 ** zoom;
