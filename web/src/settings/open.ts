import { useSyncExternalStore } from "react";
import type { en } from "../i18n/en";

export type SettingsPage = keyof typeof en.settings.pages;

interface State {
  isOpen: boolean;
  page: SettingsPage;
}

let state: State = { isOpen: false, page: "look" };
const listeners = new Set<() => void>();
const set = (next: Partial<State>) => {
  state = { ...state, ...next };
  for (const listener of listeners) listener();
};
const subscribe = (listener: () => void) => {
  listeners.add(listener);
  return () => listeners.delete(listener);
};

/** Any place on the page can lead to its settings. Without a page, the last one comes back. */
export const openSettings = (page: SettingsPage = state.page) => set({ isOpen: true, page });
export const closeSettings = () => set({ isOpen: false });
export const useSettings = () => useSyncExternalStore(subscribe, () => state);
