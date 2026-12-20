import { createContext, type Dispatch, type ReactNode, useContext, useReducer } from "react";
import type { Area, Choices, Query, Relation, SortKey } from "../api/client";
import { readAddress } from "./address";

/** A source or one of its folders, with the names to show above the results. */
export interface Place {
  source: number;
  folder: number | null;
  trail: string[];
}

/** The filters with a list of values. */
export type Facet = Exclude<keyof Choices, "year_from" | "year_to">;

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
  /** null: best match when there is something to match, otherwise by name. */
  sort: SortKey | null;
  descending: boolean;
}

export interface State extends Search {
  pictures: boolean;
  view: "table" | "gallery";
  map: boolean;
  selected: string | null;
  /** The dataset whose attribute table is open, and the row chosen in it. */
  table: { uid: string; name: string; row: number | null } | null;
  /** What the lower pane shows while a table is open. */
  pane: "results" | "table";
  /** The file to open when the client is installed; empty without one; null: no question. */
  client: string | null;
  notice: { text: string; bad: boolean } | null;
}

export type Action =
  | { do: "go"; place: Place | null }
  | { do: "text"; text: string }
  | { do: "toggle"; facet: Facet; value: string }
  | { do: "choose"; facet: Facet; values: string[] }
  | { do: "years"; years: Search["years"] }
  | { do: "area"; area: Area | null; name?: string | null }
  | { do: "relation"; relation: Relation }
  | { do: "follow"; on: boolean }
  | { do: "moved"; box: [number, number, number, number] }
  | { do: "clear" }
  | { do: "restore"; search: Search }
  | { do: "sort"; by: SortKey }
  | { do: "pictures"; show: boolean }
  | { do: "view"; view: State["view"] }
  | { do: "toggleMap" }
  | { do: "select"; uid: string | null }
  | { do: "openTable"; uid: string; name: string }
  | { do: "closeTable" }
  | { do: "pane"; pane: State["pane"] }
  | { do: "row"; fid: number | null }
  | { do: "notify"; text: string; bad?: boolean }
  | { do: "client"; uid: string | null }
  | { do: "dismiss" };

export const nothing: Search = {
  place: null,
  text: "",
  area: null,
  areaName: null,
  relation: "intersects",
  follow: false,
  choices: {},
  years: [null, null],
  sort: null,
  descending: false,
};

export const initial: State = {
  ...nothing,
  pictures: false,
  view: "table",
  map: true,
  selected: null,
  table: null,
  pane: "results",
  client: null,
  notice: null,
};

export function reduce(state: State, action: Action): State {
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
      return { ...state, years: action.years };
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
      return { ...state, ...action.search };
    case "sort":
      return { ...state, ...nextSort(state, action.by) };
    case "pictures":
      return { ...state, pictures: action.show };
    case "view":
      return { ...state, view: action.view };
    case "toggleMap":
      return { ...state, map: !state.map };
    case "select":
      return { ...state, selected: action.uid };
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
      return { ...state, notice: { text: action.text, bad: action.bad ?? false } };
    case "dismiss":
      return { ...state, notice: null };
  }
}

/** Newest and largest first is what people look for; names start at A. */
function nextSort(state: State, by: SortKey): Pick<State, "sort" | "descending"> {
  if (by === "best") return { sort: null, descending: false };
  if (sortOf(state) === by) return { sort: by, descending: !state.descending };
  return { sort: by, descending: ["size", "modified", "year"].includes(by) };
}

export const canRank = (search: Search) => search.text.trim() !== "" || search.area !== null;

export const sortOf = (search: Search): SortKey =>
  search.sort ?? (canRank(search) ? "best" : "name");

/** The question for the server. */
export function queryOf(state: State): Query {
  const choices: Choices = { year_from: state.years[0], year_to: state.years[1] };
  for (const [facet, values] of Object.entries(state.choices)) {
    if (values.length > 0) choices[facet as Facet] = values;
  }
  return {
    text: state.text.trim(),
    source: state.place?.source ?? null,
    folder: state.place?.folder ?? null,
    area: state.area,
    relation: state.relation,
    choices,
    pictures: state.pictures,
  };
}

/** Is anything narrowed down, apart from the folder? */
export const isFiltered = (search: Search) =>
  canRank(search) ||
  search.years.some((year) => year !== null) ||
  Object.values(search.choices).some((values) => values.length > 0);

const PICTURES = "geodacat.pictures";
export const rememberPictures = (show: boolean) => localStorage.setItem(PICTURES, String(show));

const start = (): State => ({
  ...initial,
  ...readAddress(window.location.hash),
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
