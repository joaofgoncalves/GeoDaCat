import { ChevronRight } from "lucide-react";
import type { DragEvent, ReactNode } from "react";
import { en, number } from "../i18n/en";

/** Lets a long path continue on the next line after a slash, not inside a word. */
function breakable(text: string): ReactNode {
  const parts = text.split(/(?<=[\\/])(?![\\/])/);
  if (parts.length < 2) return text;
  return parts.map((part, i) => [part, <wbr key={i} />]);
}

interface Props {
  icon: ReactNode;
  name: string;
  title?: string;
  count: number | null;
  /** Something short that says of which kind it is. */
  badge?: ReactNode;
  current: boolean;
  onSelect: () => void;
  depth?: number;
  open?: boolean;
  onToggle?: () => void;
  /** What the arrow does, where it opens something else than folders. */
  toggleLabel?: string;
  /** What to do with something that is dragged here. */
  drop?: Drop;
  drag?: (event: DragEvent) => void;
  children?: ReactNode;
}

export interface Drop {
  over: boolean;
  onDragOver: (event: DragEvent) => void;
  onDragLeave: () => void;
  onDrop: (event: DragEvent) => void;
}

/** One line of a tree on the left: sources, folders, projects, searches. */
export function TreeRow(props: Props) {
  const { icon, name, title, count, current, onSelect, depth = 0, open, onToggle, drop } = props;
  const handlers = drop && {
    onDragOver: drop.onDragOver,
    onDragLeave: drop.onDragLeave,
    onDrop: drop.onDrop,
  };
  return (
    // biome-ignore lint/a11y/noStaticElementInteractions: dragging has a menu as its equal
    <div
      className={`row${current ? " current" : ""}${drop?.over ? " drop" : ""}`}
      style={{ paddingLeft: 4 + depth * 14 }}
      draggable={props.drag !== undefined}
      onDragStart={props.drag}
      {...handlers}
    >
      {onToggle ? (
        <button
          type="button"
          className="twisty"
          aria-expanded={open}
          aria-label={props.toggleLabel ?? en.sources.expand(name)}
          onClick={onToggle}
        >
          <ChevronRight size={14} />
        </button>
      ) : (
        <span className="twisty" />
      )}
      <button
        type="button"
        className="row-name"
        aria-current={current ? "true" : undefined}
        title={title}
        onClick={onSelect}
        onDoubleClick={onToggle}
      >
        {icon}
        <span className="name">{breakable(name)}</span>
        {props.badge && <span className="kind-label">{props.badge}</span>}
        {count !== null && <span className="count">{number(count)}</span>}
      </button>
      {props.children}
    </div>
  );
}
