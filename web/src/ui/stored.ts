import { useSyncExternalStore } from "react";

export interface Stored<T> {
  get: () => T;
  set: (next: T) => void;
  use: () => T;
}

/** A choice about the look of the page. Kept by the browser, and shared by all who show it. */
export function stored<T>(key: string, initial: T): Stored<T> {
  const listeners = new Set<() => void>();
  let value = read(key, initial);
  const get = () => value;
  const subscribe = (listener: () => void) => {
    listeners.add(listener);
    return () => listeners.delete(listener);
  };
  return {
    get,
    set: (next) => {
      value = next;
      localStorage.setItem(key, JSON.stringify(next));
      for (const listener of listeners) listener();
    },
    use: () => useSyncExternalStore(subscribe, get),
  };
}

function read<T>(key: string, initial: T): T {
  try {
    const text = localStorage.getItem(key);
    return text === null ? initial : (JSON.parse(text) as T);
  } catch {
    return initial; // written by another version, or no storage at all
  }
}
