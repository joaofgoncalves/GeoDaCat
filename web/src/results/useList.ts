import { type KeyboardEvent, type MouseEvent, useEffect, useRef } from "react";
import { api, type Item, unwrap } from "../api/client";
import { isMarked, queryOf, sortOf, useAppState } from "../state/state";

export interface ListProps {
  total: number;
  row: (index: number) => Item | undefined;
  onRange: (first: number, last: number) => void;
}

/** Picking several datasets, as in Explorer: Ctrl adds one, Shift everything in between. */
export function usePicking({ row }: ListProps) {
  const [state, dispatch] = useAppState();
  const anchor = useRef(0);

  const toggle = (item: Item, index: number, also: string[] = []) => {
    anchor.current = index;
    dispatch({ do: "mark", uids: [item.uid, ...also], on: !isMarked(state, item.uid) });
  };
  /** The row that was clicked before is meant to be part of it, as long as it is in the list. */
  const clicked = () => {
    const before = row(anchor.current)?.uid;
    const isFirst = state.marked.size === 0 && !state.allMarked;
    return isFirst && before && before === state.selected ? [before] : [];
  };
  const range = async (index: number) => {
    const first = Math.min(anchor.current, index);
    const body = { query: queryOf(state), sort: sortOf(state), descending: state.descending };
    const limit = Math.min(10_000, Math.abs(anchor.current - index) + 1);
    const near = Array.from({ length: limit }, (_, i) => row(first + i)?.uid);
    // What has not been on the screen yet is only known to the server.
    const uids = near.every((uid) => uid !== undefined)
      ? (near as string[])
      : await unwrap(api.POST("/api/search/uids", { body: { ...body, offset: first, limit } }));
    dispatch({ do: "unmark" });
    dispatch({ do: "mark", uids, on: true });
  };
  return {
    /** The tick box before a name. */
    toggle,
    onClick: (event: MouseEvent, item: Item, index: number) => {
      if (event.shiftKey) {
        range(index);
      } else if (event.ctrlKey || event.metaKey) {
        toggle(item, index, clicked());
      } else {
        anchor.current = index;
        dispatch({ do: "unmark" });
      }
      dispatch({ do: "select", uid: item.uid });
    },
    /** Keys that pick. Says whether the key was one of them. */
    onKey: (event: KeyboardEvent, item: Item | undefined, index: number): boolean => {
      if (event.key === " " && item) toggle(item, index);
      else if (event.key === "a" && (event.ctrlKey || event.metaKey)) dispatch({ do: "markAll" });
      else if (event.key === "Escape" && (state.marked.size > 0 || state.allMarked))
        dispatch({ do: "unmark" });
      else return false;
      event.preventDefault();
      return true;
    },
    extendTo: range,
  };
}

/** Arrow keys move the selection; `across` is the number of items side by side. */
export function useListKeys(
  { total, row }: ListProps,
  picking: ReturnType<typeof usePicking>,
  visible: { first: number; last: number },
  scrollTo: (index: number) => void,
  across = 1,
) {
  const [state, dispatch] = useAppState();
  return (event: KeyboardEvent) => {
    let at = -1;
    for (let i = visible.first; i <= visible.last; i++) {
      if (state.selected !== null && row(i)?.uid === state.selected) at = i;
    }
    if (picking.onKey(event, at === -1 ? undefined : row(at), at)) return;
    const screen = Math.max(across, visible.last - visible.first - across);
    const steps: Record<string, number> = {
      ArrowDown: across,
      ArrowUp: -across,
      PageDown: screen,
      PageUp: -screen,
      Home: -total,
      End: total,
      ...(across > 1 ? { ArrowRight: 1, ArrowLeft: -1 } : {}),
    };
    const step = steps[event.key];
    if (step === undefined || total === 0) return;
    event.preventDefault();
    // Without a selection in sight, the first key press selects the first visible item.
    const next = at === -1 ? visible.first : Math.min(total - 1, Math.max(0, at + step));
    scrollTo(next);
    const item = row(next);
    if (item) dispatch({ do: "select", uid: item.uid });
    if (event.shiftKey) picking.extendTo(next);
  };
}

/** A new filter or order starts at the top again. */
export function useScrollReset(element: { current: HTMLElement | null }) {
  const [state] = useAppState();
  const asked = JSON.stringify([queryOf(state), sortOf(state), state.descending]);
  useEffect(() => {
    if (asked) element.current?.scrollTo({ top: 0 });
  }, [asked, element]);
}

export const optionId = (uid: string) => `result-${uid}`;
