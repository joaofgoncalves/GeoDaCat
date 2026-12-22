import type { ServiceLayer, Source } from "../api/client";

export type Line = { folder: string; layer?: never } | { folder?: never; layer: ServiceLayer };

/** Layers with all of the words, in any order, in their name, title, group or description. */
export function matching(layers: ServiceLayer[], text: string): ServiceLayer[] {
  const words = plain(text).split(/\s+/).filter(Boolean);
  if (words.length === 0) return layers;
  return layers.filter((layer) => {
    const all = plain([layer.title, layer.name, layer.folder, layer.abstract].join(" "));
    return words.every((word) => all.includes(word));
  });
}

export function grouped<T>(items: T[], keyOf: (item: T) => string): [string, T[]][] {
  const groups = new Map<string, T[]>();
  for (const item of items) {
    const members = groups.get(keyOf(item));
    if (members) members.push(item);
    else groups.set(keyOf(item), [item]);
  }
  return [...groups];
}

/** Without accents and capitals. */
export const plain = (text: string) =>
  text
    .normalize("NFD")
    .replace(/\p{Diacritic}/gu, "")
    .toLowerCase();

/** Layers under the headings of their groups, in the order of the service. */
export function linesOf(layers: ServiceLayer[]): Line[] {
  const groups = grouped(layers, (layer) => layer.folder);
  if (groups.length < 2) return layers.map((layer) => ({ layer }));
  return groups.flatMap(([folder, members]) => [
    ...(folder ? [{ folder: folder.replaceAll("/", " › ") }] : []),
    ...members.map((layer) => ({ layer })),
  ]);
}

const byText = (a: string, b: string) =>
  a.localeCompare(b, undefined, { numeric: true, sensitivity: "base" });

/** Services in the groups that the user has made. Those without one come first. */
export function shelved(services: Source[]): { shelf: string; services: Source[] }[] {
  return grouped(services, (one) => one.shelf)
    .map(([shelf, members]) => ({
      shelf,
      services: members.toSorted((a, b) => byText(a.name, b.name) || a.id - b.id),
    }))
    .sort((a, b) => Number(a.shelf !== "") - Number(b.shelf !== "") || byText(a.shelf, b.shelf));
}

export const shelvesOf = (sources: Source[] | undefined): string[] =>
  shelved(sources?.filter((one) => one.service) ?? [])
    .map(({ shelf }) => shelf)
    .filter(Boolean);
