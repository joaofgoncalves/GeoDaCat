import type { Project } from "../api/client";
import { en } from "../i18n/en";
import { type Branch, flat, treeOf } from "../organise/projectTree";
import type { State } from "../state/state";
import type { MapEntry } from "./queries";

export type Sorting = "changed" | "name";

/** Without capitals and accents, as people type when they are in a hurry. */
const plain = (text: string) => text.normalize("NFD").replace(/\p{M}/gu, "").toLowerCase();

export interface View {
  maps: MapEntry[];
  /** How many there are before the words are looked at. */
  here: number;
  project: Project | null;
  /** The names that lead to it. Null: all maps. */
  trail: string[] | null;
  placeOf: (map: MapEntry) => string | null;
}

/** The maps of a project with those of the projects below it, as with its data. A project that is
 *  gone shows everything. */
export function viewOf(
  maps: MapEntry[],
  projects: Project[] | undefined,
  place: State["mapsIn"],
  text: string,
): View {
  const branches = new Map(flat(treeOf(projects ?? [])).map((one) => [one.project.id, one]));
  const branch: Branch | undefined = typeof place === "number" ? branches.get(place) : undefined;
  const inside = new Set(branch && flat([branch]).map((one) => one.project.id));
  const here = maps.filter((map) =>
    branch ? map.project !== null && inside.has(map.project) : place !== "none" || !map.project,
  );
  const placeOf = (map: MapEntry) =>
    (map.project !== null && branches.get(map.project)?.trail.join(" / ")) || null;
  const words = plain(text).split(/\s+/).filter(Boolean);
  const matches = (map: MapEntry) => {
    const said = plain(`${map.name} ${placeOf(map) ?? ""}`);
    return words.every((word) => said.includes(word));
  };
  return {
    maps: here.filter(matches),
    here: here.length,
    project: branch?.project ?? null,
    trail: branch?.trail ?? (place === "none" ? [en.maps.loose] : null),
    placeOf,
  };
}

export const sorted = (maps: MapEntry[], by: Sorting) =>
  by === "changed"
    ? maps // as the server hands them over
    : [...maps].sort((a, b) =>
        a.name.localeCompare(b.name, undefined, { numeric: true, sensitivity: "base" }),
      );
