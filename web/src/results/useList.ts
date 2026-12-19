import { type KeyboardEvent, useEffect } from "react";
import type { Item } from "../api/client";
import { queryOf, sortOf, useAppState } from "../state/state";

export interface ListProps {
  total: number;
  row: (index: number) => Item | undefined;
  onRange: (first: number, last: number) => void;
}

/** Arrow keys move the selection; `across` is the number of items side by side. */
export function useListKeys(
  { total, row }: ListProps,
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
