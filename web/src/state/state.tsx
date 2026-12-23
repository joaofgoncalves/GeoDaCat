import { createContext, type Dispatch, type ReactNode, useContext, useReducer } from "react";
import type { Area, Choices, Query, Relation, Selection, SortKey } from "../api/client";
import { firstDay, lastDay } from "../ui/dates";
import { readAddress, readWorkspace } from "./address";

/** A source, one of its folders or a project, with the names to show above the results. */
export interface Place {
  source: number | null;
  folder: number | null;
  project?: number | null;
  trail: string[];
}

/** The filters with a list of values. */
export type Facet = Exclude<
  keyof Choices,
  "year_from" | "year_to" | "day_from" | "day_to" | "day_touches" | "date_of"
>;

/** What is being searched. The address of the page carries all of it. */
export interface Search {
  place: Place | null;
  text: string;
  area: Area | null;
  areaName: string | null; // of the town or dataset it was made from
  relation: Relation;
  /** The area is whatever the map shows, and moves with it. */
  follow: boolean;
  choices: Partial<Record<Facet, string[]>>;
  years: [number | null, number | null];
  /** Exact days, as ISO, in the place of years. */
  days: [string | null, string | null];
  /** The dates are those on which files were changed, not those of the data. */
  fileDates: boolean;
  /** With exact days: also what is known only by its month or year. */
  rough: boolean;
  /** null: best match when there is something to match, otherwise by name. */
  sort: SortKey | null;
  descending: boolean;
}

export interface Picked {
  uid: string;
  name: string;
  /** Shapes instead of pixels. */
  isVector?: boolean;
}

export interface State extends Search {
  pictures: boolean;
  view: "table" | "gallery" | "overview";
  selected: string | null;
  /** Datasets that were picked together, for actions on all of them. */
  marked: ReadonlySet<string>;
  /** Everything that the search finds is picked, whether or not it has been loaded. */
  allMarked: boolean;
  /** What was taken out again after everything was picked. */
  spared: ReadonlySet<string>;
  /** The dataset whose attribute table is open, and the row chosen in it. */
  table: { uid: string; name: string; row: number | null } | null;
  /** What the lower pane shows while a table is open. */
  pane: "results" | "table";
  /** The file to open when the client is installed; empty without one; null: no question. */
  client: string | null;
  /** `undo` is the number of the change that the message is about. */
  /** The dataset whose place is being drawn on the map. */
  placing: { uid: string; name: string } | null;
  /** The raster that is open on the map in full detail, and the one it is compared with. */
  image: Picked | null;
  compare: Picked | null;
  notice: { text: string; bad: boolean; undo: number | null } | null;
  /** Finding data, or making maps; and the map that is open. */
  workspace: "data" | "maps";
  map: string | null;
  /** Which maps the list shows: those of a project, those in none, or all. */
  mapsIn: number | "none" | null;
}

export type Action =
  | { do: "go"; place: Place | null }
  | { do: "text"; text: string }
  | { do: "toggle"; facet: Facet; value: string }
  | { do: "choose"; facet: Facet; values: string[] }
  | { do: "years"; years: Search["years"] }
  /** Two years, or months and days, as ISO. */
  | { do: "range"; range: Range }
  | { do: "dating"; fileDates?: boolean; rough?: boolean }
  | { do: "area"; area: Area | null; name?: string | null }
  | { do: "relation"; relation: Relation }
  | { do: "follow"; on: boolean }
  | { do: "moved"; box: [number, number, number, number] }
  | { do: "clear" }
  | { do: "restore"; search: Search }
  | { do: "sort"; by: SortKey }
  | { do: "pictures"; show: boolean }
  | { do: "view"; view: State["view"] }
  | { do: "select"; uid: string | null }
  | { do: "mark"; uids: string[]; on: boolean }
  | { do: "markAll" }
  | { do: "unmark" }
  | { do: "openTable"; uid: string; name: string }
  | { do: "closeTable" }
  | { do: "pane"; pane: State["pane"] }
  | { do: "row"; fid: number | null }
  /** A minor message never takes the place of another one. */
  | { do: "notify"; text: string; bad?: boolean; undo?: number | null; minor?: boolean }
  | { do: "client"; uid: string | null }
  | { do: "placing"; target: State["placing"] }
  | { do: "image"; image: Picked | null }
  | { do: "compare"; compare: Picked | null }
  /** Takes this message away, but not another one that has come in its place. */
  | { do: "dismiss"; notice: State["notice"] }
  /** Without `mapsIn`, the list stays where it was. */
  | {
      do: "workspace";
      workspace: State["workspace"];
      map?: string | null;
      mapsIn?: State["mapsIn"];
    };

export const nothing: Search = {
  place: null,
  text: "",
  area: null,
  areaName: null,
  relation: "intersects",
  follow: false,
  choices: {},
  years: [null, null],
  days: [null, null],
  fileDates: false,
  rough: false,
  sort: null,
  descending: false,
};

export const initial: State = {
  ...nothing,
  pictures: false,
  view: "table",
  selected: null,
  marked: new Set(),
  allMarked: false,
  spared: new Set(),
  table: null,
  pane: "results",
  client: null,
  placing: null,
  image: null,
  compare: null,
  notice: null,
  workspace: "data",
  map: null,
  mapsIn: null,
};

/** After these, other datasets are in the results, and what was picked may be out of sight. */
const NEW_RESULTS: ReadonlySet<Action["do"]> = new Set([
  "go",
  "text",
  "toggle",
  "choose",
  "years",
  "range",
  "dating",
  "area",
  "relation",
  "follow",
  "clear",
  "restore",
  "pictures",
] as const);

export function reduce(state: State, action: Action): State {
  const next = step(state, action);
  const isNew = NEW_RESULTS.has(action.do) || (action.do === "moved" && state.follow);
  return isNew && (state.marked.size > 0 || state.allMarked) ? { ...next, ...unmarked } : next;
}

const unmarked = { marked: new Set<string>(), allMarked: false, spared: new Set<string>() };

function step(state: State, action: Action): State {
  switch (action.do) {
    case "go":
      return { ...state, place: action.place };
    case "text":
      return { ...state, text: action.text };
    case "toggle": {
      const now = state.choices[action.facet] ?? [];
      const values = now.includes(action.value)
        ? now.filter((value) => value !== action.value)
        : [...now, action.value];
      return { ...state, choices: { ...state.choices, [action.facet]: values } };
    }
    case "choose":
      return { ...state, choices: { ...state.choices, [action.facet]: action.values } };
    case "years":
      return { ...state, years: action.years, days: [null, null] };
    case "range":
      return { ...state, ...asYearsOrDays(action.range, rangeOf(state)) };
    case "dating":
      return {
        ...state,
        fileDates: action.fileDates ?? state.fileDates,
        rough: action.rough ?? state.rough,
      };
    case "area":
      return { ...state, area: action.area, areaName: action.name ?? null, follow: false };
    case "relation":
      return { ...state, relation: action.relation };
    case "follow":
      return { ...state, follow: action.on, area: null, areaName: null, relation: "intersects" };
    case "moved": {
      if (!state.follow) return state;
      const [west, south, east, north] = action.box;
      return { ...state, area: { type: "box", west, south, east, north } };
    }
    case "clear":
      return { ...state, ...nothing, sort: state.sort, descending: state.descending };
    case "restore":
      // A search that was saved by an older version may lack what came later.
      return { ...state, ...nothing, ...action.search };
    case "sort":
      return { ...state, ...nextSort(state, action.by) };
    case "pictures":
      return { ...state, pictures: action.show };
    case "view":
      return { ...state, view: action.view };
    case "select":
      return { ...state, selected: action.uid };
    case "mark": {
      // Of everything, only the exceptions are remembered: the rest may never have been loaded.
      const kept = new Set(state.allMarked ? state.spared : state.marked);
      const isAdded = action.on !== state.allMarked;
      for (const uid of action.uids) isAdded ? kept.add(uid) : kept.delete(uid);
      return state.allMarked ? { ...state, spared: kept } : { ...state, marked: kept };
    }
    case "markAll":
      return { ...state, ...unmarked, allMarked: true };
    case "unmark":
      return { ...state, ...unmarked };
    case "openTable": {
      const { uid, name } = action;
      const table = state.table?.uid === uid ? state.table : { uid, name, row: null };
      return { ...state, table, pane: "table", selected: uid };
    }
    case "closeTable":
      return { ...state, table: null, pane: "results" };
    case "pane":
      return { ...state, pane: action.pane };
    case "row":
      return { ...state, table: state.table && { ...state.table, row: action.fid } };
    case "client":
      return { ...state, client: action.uid };
    case "notify":
      if (action.minor && state.notice) return state;
      return {
        ...state,
        notice: { text: action.text, bad: action.bad ?? false, undo: action.undo ?? null },
      };
    case "placing":
      return { ...state, placing: action.target };
    case "image":
      if (action.image?.uid === state.image?.uid) return state;
      return { ...state, image: action.image, compare: null };
    case "compare":
      return { ...state, compare: action.compare };
    case "dismiss":
      return action.notice === state.notice ? { ...state, notice: null } : state;
    case "workspace":
      return {
        ...state,
        workspace: action.workspace,
        map: action.map ?? null,
        mapsIn: action.mapsIn === undefined ? state.mapsIn : action.mapsIn,
      };
  }
}

/** Newest and largest first is what people look for; names start at A. */
function nextSort(state: State, by: SortKey): Pick<State, "sort" | "descending"> {
  if (by === "best") return { sort: null, descending: false };
  if (sortOf(state) === by) return { sort: by, descending: !state.descending };
  return { sort: by, descending: ["size", "modified", "year", "acquired"].includes(by) };
}

type Range = [string | null, string | null];

/** From and to, each as a year or a day. */
export const rangeOf = ({ years, days }: Pick<Search, "years" | "days">): Range => [
  days[0] ?? years[0]?.toString() ?? null,
  days[1] ?? years[1]?.toString() ?? null,
];

/** Older addresses and saved searches may hold years and days together. The narrower ones count. */
export function narrower(
  years: Search["years"],
  days: Search["days"],
): Pick<Search, "years" | "days"> {
  if (days.every((day) => day === null)) return { years, days };
  const [first, last] = [
    years[0] ? `${years[0]}-01-01` : null,
    years[1] ? `${years[1]}-12-31` : null,
  ];
  const known = (ends: (string | null)[]) => ends.filter((end) => end !== null).toSorted();
  return {
    years: [null, null],
    days: [known([first, days[0]]).at(-1) ?? null, known([last, days[1]])[0] ?? null],
  };
}

export const hasDates = (search: Search) => rangeOf(search).some((end) => end !== null);

/** Two years are asked as such. As soon as one end is a month or a day, exact days count. When the
 * end would lie before the beginning, the one that was not changed gives way. */
export function asYearsOrDays(
  [from, to]: Range,
  [before]: Range = [null, null],
): Pick<Search, "years" | "days"> {
  let ends: Range = [from, to];
  if (from && to && firstDay(from) > lastDay(to)) {
    ends = from === before ? [null, to] : [from, null];
  }
  const [first, last] = ends;
  if (ends.every((end) => end === null || end.length === 4)) {
    return {
      years: [first && Number(first), last && Number(last)] as Search["years"],
      days: [null, null],
    };
  }
  return { years: [null, null], days: [first && firstDay(first), last && lastDay(last)] };
}

export const canRank = (search: Search) => search.text.trim() !== "" || search.area !== null;

export const sortOf = (search: Search): SortKey =>
  search.sort ?? (canRank(search) ? "best" : "name");

/** A project as the place to search in. */
export const placeOf = (id: number, trail: string[]): Place => ({
  source: null,
  folder: null,
  project: id,
  trail,
});

/** The question for the server. */
export function queryOf(state: State): Query {
  const choices: Choices = {
    year_from: state.years[0],
    year_to: state.years[1],
    day_from: state.days[0],
    day_to: state.days[1],
    day_touches: state.rough,
    date_of: state.fileDates ? "file" : "data",
  };
  for (const [facet, values] of Object.entries(state.choices)) {
    if (values.length > 0) choices[facet as Facet] = values;
  }
  return {
    text: state.text.trim(),
    source: state.place?.source ?? null,
    folder: state.place?.folder ?? null,
    project: state.place?.project ?? null,
    area: state.area,
    relation: state.relation,
    choices,
    pictures: state.pictures,
  };
}

export const isMarked = (state: State, uid: string) =>
  state.allMarked ? !state.spared.has(uid) : state.marked.has(uid);

/** How many are picked, of `total` in the results. */
export const markedCount = (state: State, total: number) =>
  state.allMarked ? Math.max(0, total - state.spared.size) : state.marked.size;

/** What was picked, in the form the server takes. */
export const selectionOf = (state: State): Selection =>
  state.allMarked
    ? { query: queryOf(state), without: [...state.spared] }
    : { uids: [...state.marked] };

/** How many filters are set. Words and areas are seen elsewhere. */
export const filterCount = (search: Search) =>
  Object.values(search.choices).reduce((sum, values) => sum + values.length, 0) +
  Number(hasDates(search));

/** Is anything narrowed down, apart from the folder? */
export const isFiltered = (search: Search) =>
  canRank(search) ||
  hasDates(search) ||
  Object.values(search.choices).some((values) => values.length > 0);

const PICTURES = "geodacat.pictures";
export const rememberPictures = (show: boolean) => localStorage.setItem(PICTURES, String(show));

const start = (): State => ({
  ...initial,
  ...readAddress(window.location.hash),
  ...readWorkspace(window.location.hash),
  pictures: localStorage.getItem(PICTURES) === "true",
});

const Context = createContext<[State, Dispatch<Action>] | null>(null);

export function StateProvider({ children }: { children: ReactNode }) {
  return (
    <Context.Provider value={useReducer(reduce, undefined, start)}>{children}</Context.Provider>
  );
}

export function useAppState(): [State, Dispatch<Action>] {
  const value = useContext(Context);
  if (!value) throw new Error("StateProvider is missing");
  return value;
}
