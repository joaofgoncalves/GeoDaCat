import { createContext, type Dispatch, type ReactNode, useContext, useReducer } from "react";
import type { Kind } from "../api/client";

export type SortKey = "name" | "kind" | "format" | "crs" | "size" | "modified" | "folder";

/** A source or one of its folders, with the names to show above the results. */
export interface Place {
  source: number;
  folder: number | null;
  trail: string[];
}

export interface State {
  place: Place | null;
  kinds: Kind[];
  text: string;
  sort: SortKey;
  descending: boolean;
  view: "table" | "gallery";
  map: boolean;
  selected: string | null;
  notice: { text: string; bad: boolean } | null;
}

export type Action =
  | { do: "go"; place: Place | null }
  | { do: "toggleKind"; kind: Kind }
  | { do: "filter"; text: string }
  | { do: "clearFilters" }
  | { do: "sort"; by: SortKey }
  | { do: "view"; view: State["view"] }
  | { do: "toggleMap" }
  | { do: "select"; uid: string | null }
  | { do: "notify"; text: string; bad?: boolean }
  | { do: "dismiss" };

export const initial: State = {
  place: null,
  kinds: [],
  text: "",
  sort: "name",
  descending: false,
  view: "table",
  map: true,
  selected: null,
  notice: null,
};

export function reduce(state: State, action: Action): State {
  switch (action.do) {
    case "go":
      return { ...state, place: action.place };
    case "toggleKind": {
      const on = state.kinds.includes(action.kind);
      const kinds = on
        ? state.kinds.filter((kind) => kind !== action.kind)
        : [...state.kinds, action.kind];
      return { ...state, kinds };
    }
    case "filter":
      return { ...state, text: action.text };
    case "clearFilters":
      return { ...state, place: null, kinds: [], text: "" };
    case "sort":
      // Newest and largest first is what people look for; names start at A.
      return {
        ...state,
        sort: action.by,
        descending:
          state.sort === action.by
            ? !state.descending
            : action.by === "size" || action.by === "modified",
      };
    case "view":
      return { ...state, view: action.view };
    case "toggleMap":
      return { ...state, map: !state.map };
    case "select":
      return { ...state, selected: action.uid };
    case "notify":
      return { ...state, notice: { text: action.text, bad: action.bad ?? false } };
    case "dismiss":
      return { ...state, notice: null };
  }
}

const Context = createContext<[State, Dispatch<Action>] | null>(null);

export function StateProvider({ children }: { children: ReactNode }) {
  return <Context.Provider value={useReducer(reduce, initial)}>{children}</Context.Provider>;
}

export function useAppState(): [State, Dispatch<Action>] {
  const value = useContext(Context);
  if (!value) throw new Error("StateProvider is missing");
  return value;
}
