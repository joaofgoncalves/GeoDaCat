import {
  Maximize2,
  Minimize2,
  PanelBottomClose,
  PanelBottomOpen,
  PanelLeftClose,
  PanelLeftOpen,
  PanelRightClose,
  PanelRightOpen,
  PanelTopClose,
  PanelTopOpen,
} from "lucide-react";
import { en } from "../i18n/en";
import { whenVisible } from "../ui/whenVisible";
import { type Large, type Pane, useLayout } from "./layout";

const t = en.layout;
/** Each icon shows the side that its pane closes to. */
const CLOSE = {
  left: PanelLeftClose,
  details: PanelRightClose,
  map: PanelTopClose,
  list: PanelBottomClose,
};
export const OPEN = {
  left: PanelLeftOpen,
  details: PanelRightOpen,
  map: PanelTopOpen,
  list: PanelBottomOpen,
};
const isLarge = (pane: Pane): pane is Large => pane === "map" || pane === "list";

export const titleOf = (pane: Pane, isClosed: boolean) => {
  const key = t.keys[pane];
  const text = isClosed ? t.open[pane] : t.close[pane];
  return key ? `${text} (${key})` : text;
};

/** Closes a pane, and gives the map or the list all the space. */
export function PaneButtons({ pane }: { pane: Pane }) {
  const layout = useLayout();
  if (!layout) return null;
  const isClosed = layout.closed[pane];
  const Icon = (isClosed ? OPEN : CLOSE)[pane];
  const isFull = layout.full === pane;
  return (
    <span className="pane-buttons">
      {isLarge(pane) && !isClosed && (
        <button
          type="button"
          className="icon-button"
          aria-label={isFull ? t.back : t.fill[pane]}
          title={isFull ? t.back : t.fill[pane]}
          aria-pressed={isFull}
          onClick={() => layout.fill(pane)}
        >
          {isFull ? <Minimize2 size={14} /> : <Maximize2 size={14} />}
        </button>
      )}
      <button
        type="button"
        className="icon-button"
        aria-label={isClosed ? t.open[pane] : t.close[pane]}
        title={titleOf(pane, isClosed)}
        aria-expanded={!isClosed}
        data-pane={pane}
        onClick={() => {
          layout.toggle(pane);
          // The button for the way back is often another one, in another place.
          const wayBack = `[data-pane="${pane}"][aria-expanded="${isClosed}"]`;
          whenVisible(wayBack, (button) => button.focus({ preventScroll: true }));
        }}
      >
        <Icon size={16} />
      </button>
    </span>
  );
}
