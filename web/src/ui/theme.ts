import { useEffect, useSyncExternalStore } from "react";
import { stored } from "./stored";

export type Theme = "light" | "dark" | "system";
export const chosenTheme = stored<Theme>("geodacat.theme", "light");

const dark = window.matchMedia("(prefers-color-scheme: dark)");
const subscribe = (listener: () => void) => {
  dark.addEventListener("change", listener);
  return () => dark.removeEventListener("change", listener);
};

/** Whether the page is dark now, by the user's choice or that of Windows. */
export function useDark(): boolean {
  const theme = chosenTheme.use();
  const system = useSyncExternalStore(subscribe, () => dark.matches);
  return theme === "system" ? system : theme === "dark";
}

/** Tells the style sheet. Once, at the top of the page. */
export function useTheme() {
  const isDark = useDark();
  useEffect(() => {
    document.documentElement.dataset.theme = isDark ? "dark" : "light";
  }, [isDark]);
}
