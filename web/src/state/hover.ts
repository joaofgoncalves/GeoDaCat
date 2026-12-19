import { useSyncExternalStore } from "react";

/** The dataset under the mouse, shared by map and results without redrawing the whole page. */
let current: string | null = null;
const listeners = new Set<() => void>();

export function setHovered(uid: string | null) {
  if (uid === current) return;
  current = uid;
  for (const listener of listeners) listener();
}

export function onHover(listener: () => void): () => void {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

export const hovered = () => current;

export function useIsHovered(uid: string): boolean {
  return useSyncExternalStore(onHover, () => current === uid);
}
