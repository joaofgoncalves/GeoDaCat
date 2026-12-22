import { useVirtualizer } from "@tanstack/react-virtual";
import { type DragEvent, type MouseEvent, useEffect, useRef, useState } from "react";
import type { Item } from "../api/client";
import { content, dated, day, shownName } from "../format";
import { en } from "../i18n/en";
import { useAccess } from "../network/access";
import { dragDatasets } from "../organise/drag";
import { setHovered, useIsHovered } from "../state/hover";
import { isMarked, useAppState } from "../state/state";
import { KindIcon } from "../ui/KindIcon";
import { PickBox } from "./PickBox";
import { StateMark } from "./StateMark";
import { TagMarks } from "./TagMarks";
import { Thumb } from "./Thumb";
import { type ListProps, optionId, useListKeys, usePicking, useScrollReset } from "./useList";

const CARD = 176;
const GAP = 12;
const TALL = 218;

export function Gallery(props: ListProps) {
  const { total, row, onRange } = props;
  const [state] = useAppState();
  const scroller = useRef<HTMLDivElement>(null);
  const [across, setAcross] = useState(4);
  useEffect(() => {
    const element = scroller.current;
    if (!element) return;
    const observer = new ResizeObserver(() => {
      setAcross(Math.max(1, Math.floor((element.clientWidth - GAP) / (CARD + GAP))));
    });
    observer.observe(element);
    return () => observer.disconnect();
  }, []);
  const list = useVirtualizer({
    count: Math.ceil(total / across),
    getScrollElement: () => scroller.current,
    estimateSize: () => TALL + GAP,
    overscan: 2,
  });
  const lines = list.getVirtualItems();
  const first = (lines[0]?.index ?? 0) * across;
  const last = Math.max(first, Math.min(total, ((lines.at(-1)?.index ?? 0) + 1) * across) - 1);
  useEffect(() => onRange(first, last), [first, last, onRange]);
  useScrollReset(scroller);
  const picking = usePicking(props);
  const { may_change } = useAccess();
  const anyMarked = state.allMarked || state.marked.size > 0;
  const onKeyDown = useListKeys(
    props,
    picking,
    { first, last },
    (index) => list.scrollToIndex(Math.floor(index / across)),
    across,
  );

  return (
    <div className="gallery" ref={scroller}>
      <div
        className={anyMarked ? "gallery-body picking" : "gallery-body"}
        role="listbox"
        tabIndex={0}
        aria-multiselectable="true"
        aria-label={en.results.count(total)}
        aria-activedescendant={state.selected ? optionId(state.selected) : undefined}
        style={{ height: list.getTotalSize() + GAP }}
        onKeyDown={onKeyDown}
        onMouseLeave={() => setHovered(null)}
      >
        {lines.map((line) => (
          <div
            key={line.key}
            className="gallery-line"
            role="presentation"
            style={{
              transform: `translateY(${line.start + GAP}px)`,
              gridTemplateColumns: `repeat(${across}, minmax(0, 1fr))`,
            }}
          >
            {Array.from({ length: across }, (_, i) => line.index * across + i)
              .filter((index) => index < total)
              .map((index) => {
                const item = row(index);
                return item ? (
                  <Card
                    key={item.uid}
                    item={item}
                    selected={item.uid === state.selected}
                    marked={isMarked(state, item.uid)}
                    onSelect={(event) => picking.onClick(event, item, index)}
                    onMark={() => picking.toggle(item, index)}
                    onDrag={
                      may_change
                        ? (event) => dragDatasets(event, state, item.uid, total)
                        : undefined
                    }
                  />
                ) : (
                  <div key={`empty-${index}`} className="card loading" />
                );
              })}
          </div>
        ))}
      </div>
    </div>
  );
}

interface CardProps {
  item: Item;
  selected: boolean;
  marked: boolean;
  onSelect: (event: MouseEvent) => void;
  onMark: () => void;
  onDrag?: (event: DragEvent) => void;
}

function Card({ item, selected, marked, ...on }: CardProps) {
  const hover = useIsHovered(item.uid);
  return (
    // biome-ignore lint/a11y/useKeyWithClickEvents: the list handles the keys for all its cards
    <div
      id={optionId(item.uid)}
      role="option"
      tabIndex={-1}
      aria-selected={selected || marked}
      aria-checked={marked}
      className={`card${hover ? " hover" : ""}${marked ? " marked" : ""}${
        selected ? " selected" : ""
      }${item.state === "missing" ? " faded" : ""}`}
      draggable={on.onDrag !== undefined}
      onDragStart={on.onDrag}
      onClick={on.onSelect}
      onMouseEnter={() => setHovered(item.uid)}
    >
      <PickBox marked={marked} onMark={on.onMark} />
      <Thumb item={item} icon={28} />
      <span className="card-name">
        <KindIcon kind={item.kind} />
        <span className="name" title={item.title ? `${item.title} (${item.name})` : item.name}>
          {shownName(item)}
        </span>
      </span>
      <span className="quiet name">
        {(item.mission && item.acquired
          ? [
              item.mission,
              day(item.acquired.slice(0, 10)),
              item.cloud !== null && en.content.clouds(item.cloud),
            ]
          : [item.format, content(item), item.dated && dated(item.dated)]
        )
          .filter(Boolean)
          .join(", ")}
      </span>
      <TagMarks tags={item.tags} />
      <StateMark item={item} />
    </div>
  );
}
