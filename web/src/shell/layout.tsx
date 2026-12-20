import {
  createContext,
  type ReactNode,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
} from "react";
import { type PanelImperativeHandle, usePanelRef } from "react-resizable-panels";
import { showOnMap } from "../map/camera";
import { stored } from "../ui/stored";

/** The four panes: two at the sides, which close sideways, and two on top of each other. */
export type Pane = "left" | "details" | "map" | "list";
export type Large = "map" | "list";
export type Closed = Record<Pane, boolean>;

const PANES: Pane[] = ["left", "details", "map", "list"];
export const RAIL = 38; // pixels that a closed pane at the side keeps
export const BAR = { map: 30, list: 41 }; // and those on top of each other

const allOpen: Closed = { left: false, details: false, map: false, list: false };
const closedPanes = stored<Closed>("geodacat.closedPanes", allOpen);
/** How large a pane was before it was closed, in pixels. */
const sizes = stored<Partial<Record<Pane, number>>>("geodacat.paneSizes", {});

const neighbour = (pane: Large): Large => (pane === "map" ? "list" : "map");

/** The pane that has all the space, if one does. */
export function fullPane(closed: Closed): Large | null {
  if (!closed.left || !closed.details || closed.map === closed.list) return null;
  return closed.map ? "list" : "map";
}

interface Layout {
  closed: Closed;
  full: Large | null;
  open: (pane: Pane) => void;
  toggle: (pane: Pane) => void;
  /** Gives a pane all the space, or puts the others back as they were. */
  fill: (pane: Large) => void;
  /** What a panel of the library needs to take part. */
  panel: (pane: Pane) => {
    panelRef: React.RefObject<PanelImperativeHandle | null>;
    onResize: () => void;
    collapsible: true;
    style: React.CSSProperties;
  };
}

/** null on narrow screens, where everything lies below each other and nothing is closed. */
const Context = createContext<Layout | null>(null);
export const useLayout = () => useContext(Context);

export function LayoutProvider({ children }: { children: ReactNode }) {
  const left = usePanelRef();
  const details = usePanelRef();
  const map = usePanelRef();
  const list = usePanelRef();
  const refs = useMemo(() => ({ left, details, map, list }), [left, details, map, list]);
  const [closed, setClosed] = useState(closedPanes.get);
  const before = useRef<Pane[] | null>(null); // open panes, before one of them got all the space
  const settled = useRef(false);

  // The library knows the truth, because panes are also closed and opened by dragging.
  const sync = useCallback(
    (pane: Pane) => {
      if (!settled.current) return;
      const now = refs[pane].current?.isCollapsed() ?? false;
      if (closedPanes.get()[pane] === now) return;
      closedPanes.set({ ...closedPanes.get(), [pane]: now });
      setClosed(closedPanes.get());
    },
    [refs],
  );
  useEffect(() => {
    // A window of another size can turn a thin strip into a narrow pane.
    for (const pane of PANES) if (closedPanes.get()[pane]) refs[pane].current?.collapse();
    settled.current = true;
  }, [refs]);

  const open = useCallback(
    (pane: Pane) => {
      const panel = refs[pane].current;
      if (!panel?.isCollapsed()) return;
      panel.expand();
      const size = sizes.get()[pane];
      if (size) panel.resize(size);
    },
    [refs],
  );
  const close = useCallback(
    (pane: Pane) => {
      const panel = refs[pane].current;
      if (!panel || panel.isCollapsed()) return;
      if (pane === "map" || pane === "list") open(neighbour(pane)); // one of them has to stay
      sizes.set({ ...sizes.get(), [pane]: Math.round(panel.getSize().inPixels) });
      panel.collapse();
    },
    [refs, open],
  );
  const toggle = useCallback(
    (pane: Pane) => (refs[pane].current?.isCollapsed() ? open(pane) : close(pane)),
    [refs, open, close],
  );

  const full = fullPane(closed);
  const fill = useCallback(
    (pane: Large) => {
      const others: Pane[] = ["left", "details", neighbour(pane)];
      if (full === pane) {
        for (const other of before.current ?? others) open(other);
        before.current = null;
        return;
      }
      if (full === null) before.current = others.filter((other) => !closed[other]);
      open(pane);
      for (const other of others) close(other);
    },
    [full, closed, open, close],
  );

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      const pane = { b: "left", i: "details" }[event.key.toLowerCase()] as Pane | undefined;
      if (!pane || !(event.ctrlKey || event.metaKey) || event.altKey || event.shiftKey) return;
      if (document.querySelector('[role="dialog"]')) return;
      event.preventDefault();
      toggle(pane);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [toggle]);

  const value = useMemo<Layout>(
    () => ({
      closed,
      full,
      open,
      toggle,
      fill,
      panel: (pane) => ({
        panelRef: refs[pane],
        onResize: () => sync(pane),
        collapsible: true,
        style: { overflow: "hidden" }, // what does not fit a closed pane is not there
      }),
    }),
    [closed, full, open, toggle, fill, refs, sync],
  );
  return <Context.Provider value={value}>{children}</Context.Provider>;
}

/** Shows a place on the map, and opens the map for it. null where there is no map. */
export function useShowOnMap(): ((bounds: number[]) => void) | null {
  const layout = useLayout();
  if (!layout) return null;
  return (bounds) => {
    layout.open("map");
    showOnMap(bounds);
  };
}
