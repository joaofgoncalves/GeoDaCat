/** Brings a change that was made on an older version of the map onto the newest one.
 *
 * Some changes wait for an answer of the server, such as "Fit to layers" or a template. Whatever
 * the user does meanwhile must not be lost. `base` is what the change was made on, `next` its
 * result and `now` the newest version. Where both changed the same thing, `next` wins. */
export function rebase<T>(base: T, next: T, now: T): T {
  if (now === base || same(now, base)) return next;
  if (next === base || same(next, base)) return now;
  if (isList(base) && isList(next) && isList(now)) return lists(base, next, now) as T;
  if (isRecord(base) && isRecord(next) && isRecord(now)) {
    const merged: Record<string, unknown> = {};
    for (const key of new Set([...Object.keys(now), ...Object.keys(next)]))
      merged[key] = rebase(base[key], next[key], now[key]);
    return merged as T;
  }
  return next;
}

interface Item {
  id: string;
}

/** Things with names of their own, such as layers: each is merged for itself. */
function lists(base: Item[], next: Item[], now: Item[]): Item[] {
  const find = (list: Item[], id: string) => list.find((one) => one.id === id);
  const kept = (list: Item[], other: Item[]) =>
    list.filter((one) => find(other, one.id) || !find(base, one.id));
  const shared = (list: Item[]) =>
    list.filter((one) => find(base, one.id) && find(next, one.id) && find(now, one.id));
  const names = (list: Item[]) => shared(list).map((one) => one.id);
  // The order of the change, if it is a new one. What only the other side has goes to its place.
  const [first, second] = same(names(next), names(base)) ? [now, next] : [next, now];
  const result = kept(first, second);
  second.forEach((one, at) => {
    if (!find(first, one.id) && !find(base, one.id)) result.splice(at, 0, one);
  });
  return result.map((one) => {
    const [a, b, c] = [find(base, one.id), find(next, one.id), find(now, one.id)];
    return b && c ? (a ? rebase(a, b, c) : b) : one;
  });
}

const isRecord = (one: unknown): one is Record<string, unknown> =>
  typeof one === "object" && one !== null && !Array.isArray(one);

const isList = (one: unknown): one is Item[] =>
  Array.isArray(one) && one.every((item) => isRecord(item) && typeof item.id === "string");

export const same = (a: unknown, b: unknown) => a === b || JSON.stringify(a) === JSON.stringify(b);
