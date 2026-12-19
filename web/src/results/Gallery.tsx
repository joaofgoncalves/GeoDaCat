import { useVirtualizer } from "@tanstack/react-virtual";
import { useEffect, useRef, useState } from "react";
import type { Item } from "../api/client";
import { content } from "../format";
import { en } from "../i18n/en";
import { setHovered, useIsHovered } from "../state/hover";
import { useAppState } from "../state/state";
import { KindIcon } from "../ui/KindIcon";
import { StateMark } from "./StateMark";
import { Thumb } from "./Thumb";
import { type ListProps, optionId, useListKeys, useScrollReset } from "./useList";

const CARD = 176;
const GAP = 12;
const TALL = 218;

export function Gallery(props: ListProps) {
  const { total, row, onRange } = props;
  const [state, dispatch] = useAppState();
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
  const onKeyDown = useListKeys(
    props,
    { first, last },
    (index) => list.scrollToIndex(Math.floor(index / across)),
    across,
  );

  return (
    <div className="gallery" ref={scroller}>
      <div
        className="gallery-body"
        role="listbox"
        tabIndex={0}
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
                    onSelect={() => dispatch({ do: "select", uid: item.uid })}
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

function Card(props: { item: Item; selected: boolean; onSelect: () => void }) {
  const { item, selected, onSelect } = props;
  const hover = useIsHovered(item.uid);
  return (
    // biome-ignore lint/a11y/useKeyWithClickEvents: the list handles the keys for all its cards
    <div
      id={optionId(item.uid)}
      role="option"
      tabIndex={-1}
      aria-selected={selected}
      className={`card${hover ? " hover" : ""}${item.state === "missing" ? " faded" : ""}`}
      onClick={onSelect}
      onMouseEnter={() => setHovered(item.uid)}
    >
      <Thumb item={item} icon={28} />
      <span className="card-name">
        <KindIcon kind={item.kind} />
        <span className="name" title={item.name}>
          {item.name}
        </span>
      </span>
      <span className="quiet name">
        {item.format}, {content(item)}
      </span>
      <StateMark item={item} />
    </div>
  );
}
