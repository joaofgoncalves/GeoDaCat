import { useSyncExternalStore } from "react";
import type { Source } from "../api/client";

/** How the sources are listed. Remembered on this computer. */
export interface ListView {
  /** Full paths in place of names, also for folders and in the results. */
  paths: boolean;
  sort: "name" | "added" | "datasets" | "scanned";
  /** Under a heading for each drive or network share. */
  byPlace: boolean;
}

const KEY = "geodacat.sources";
const standard: ListView = { paths: false, sort: "name", byPlace: false };

function read(): ListView {
  try {
    return { ...standard, ...JSON.parse(localStorage.getItem(KEY) ?? "{}") };
  } catch {
    return standard;
  }
}

let current: ListView | null = null;
const listeners = new Set<() => void>();
const get = () => {
  current ??= read();
  return current;
};

export function setListView(part: Partial<ListView>) {
  current = { ...get(), ...part };
  localStorage.setItem(KEY, JSON.stringify(current));
  for (const listener of listeners) listener();
}

export function useListView(): ListView {
  return useSyncExternalStore((listener) => {
    listeners.add(listener);
    return () => listeners.delete(listener);
  }, get);
}

/** The drive or the share: `D:` or `\\NAS\GIS`. Linux has drives in places such as `/media/ana/USB`. */
export function placeOf(path: string): string {
  const windows = /^\\\\[^\\]+\\[^\\]+|^[A-Za-z]:/;
  const linux = /^\/(run\/media|media)\/[^/]+\/[^/]+|^\/mnt\/[^/]+|^\/[^/]+/;
  return (path.match(windows) ?? path.match(linux))?.[0] ?? path;
}

/** A folder or file below a source, as its system writes it. */
export function joined(root: string, inside: string): string {
  if (!inside) return root;
  if (root.startsWith("/")) return `${root.replace(/\/$/, "")}/${inside}`;
  return `${root.replace(/\\$/, "")}\\${inside.replaceAll("/", "\\")}`;
}

const byText = (a: string, b: string) =>
  a.localeCompare(b, undefined, { numeric: true, sensitivity: "base" });

/** The sources in groups. Without grouping there is one group without a heading. */
export function arrange(
  sources: Source[],
  view: ListView,
  pathOf: (source: Source) => string = (source) => source.path,
): { place: string | null; sources: Source[] }[] {
  const text = (source: Source) => (view.paths ? pathOf(source) : source.name);
  const compare: Record<ListView["sort"], (a: Source, b: Source) => number> = {
    name: () => 0,
    added: (a, b) => b.id - a.id,
    datasets: (a, b) => b.datasets - a.datasets,
    scanned: (a, b) => (b.last_scan?.started_at ?? "").localeCompare(a.last_scan?.started_at ?? ""),
  };
  const sorted = sources.toSorted(
    (a, b) => compare[view.sort](a, b) || byText(text(a), text(b)) || a.id - b.id,
  );
  if (!view.byPlace) return [{ place: null, sources: sorted }];
  const groups = new Map<string, Source[]>();
  for (const source of sorted) {
    const place = placeOf(pathOf(source)).toUpperCase();
    groups.set(place, [...(groups.get(place) ?? []), source]);
  }
  return [...groups.entries()]
    .sort(([a], [b]) => byText(a, b))
    .map(([place, members]) => ({ place, sources: members }));
}
