import { useVirtualizer } from "@tanstack/react-virtual";
import { ArrowDown, ArrowUp } from "lucide-react";
import { useEffect, useRef } from "react";
import type { Item, SortKey } from "../api/client";
import { content, crsLabel, day, fileSize } from "../format";
import { en } from "../i18n/en";
import { useFolderText } from "../network/access";
import { setHovered, useIsHovered } from "../state/hover";
import { sortOf, useAppState } from "../state/state";
import { KindIcon } from "../ui/KindIcon";
import { StateMark } from "./StateMark";
import { Thumb } from "./Thumb";
import { type ListProps, optionId, useListKeys, useScrollReset } from "./useList";

const ROW = 38;
const t = en.results.columns;
const COLUMNS: { key: keyof typeof t; sort?: SortKey; right?: boolean }[] = [
  { key: "name", sort: "name" },
  { key: "format", sort: "format" },
  { key: "content" },
  { key: "crs", sort: "crs" },
  { key: "folder", sort: "folder" },
  { key: "size", sort: "size", right: true },
  { key: "modified", sort: "modified", right: true },
];

export function Table(props: ListProps) {
  const { total, row, onRange } = props;
  const [state, dispatch] = useAppState();
  const scroller = useRef<HTMLDivElement>(null);
  const list = useVirtualizer({
    count: total,
    getScrollElement: () => scroller.current,
    estimateSize: () => ROW,
    overscan: 12,
    scrollPaddingStart: 28,
  });
  const rows = list.getVirtualItems();
  const first = rows[0]?.index ?? 0;
  const last = rows.at(-1)?.index ?? 0;
  useEffect(() => onRange(first, last), [first, last, onRange]);
  useScrollReset(scroller);
  const onKeyDown = useListKeys(props, { first, last }, (index) => list.scrollToIndex(index));

  return (
    <div className="table" ref={scroller}>
      <div className="table-head">
        {COLUMNS.map(({ key, sort, right }) => (
          <span key={key} className={right ? "right" : undefined}>
            {sort ? (
              <button type="button" onClick={() => dispatch({ do: "sort", by: sort })}>
                {t[key]}
                {sortOf(state) === sort &&
                  (state.descending ? <ArrowDown size={12} /> : <ArrowUp size={12} />)}
              </button>
            ) : (
              t[key]
            )}
          </span>
        ))}
      </div>
      <div
        className="table-body"
        role="listbox"
        tabIndex={0}
        aria-label={en.results.count(total)}
        aria-activedescendant={state.selected ? optionId(state.selected) : undefined}
        style={{ height: list.getTotalSize() }}
        onKeyDown={onKeyDown}
        onMouseLeave={() => setHovered(null)}
      >
        {rows.map(({ index, start }) => {
          const item = row(index);
          return item ? (
            <TableRow
              key={item.uid}
              item={item}
              top={start}
              selected={item.uid === state.selected}
              onSelect={() => dispatch({ do: "select", uid: item.uid })}
              onOpen={() =>
                item.kind !== "raster" &&
                dispatch({ do: "openTable", uid: item.uid, name: item.name })
              }
            />
          ) : (
            <div
              key={`empty-${index}`}
              className="table-row loading"
              style={{ transform: `translateY(${start}px)` }}
            />
          );
        })}
      </div>
    </div>
  );
}

interface RowProps {
  item: Item;
  top: number;
  selected: boolean;
  onSelect: () => void;
  onOpen: () => void;
}

function TableRow({ item, top, selected, onSelect, onOpen }: RowProps) {
  const hover = useIsHovered(item.uid);
  const folder = useFolderText()(item);
  return (
    // biome-ignore lint/a11y/useKeyWithClickEvents: the list handles the keys for all its rows
    <div
      id={optionId(item.uid)}
      role="option"
      tabIndex={-1}
      aria-selected={selected}
      className={`table-row${hover ? " hover" : ""}${item.state === "missing" ? " faded" : ""}`}
      style={{ transform: `translateY(${top}px)` }}
      onClick={onSelect}
      onDoubleClick={onOpen}
      onMouseEnter={() => setHovered(item.uid)}
    >
      <span className="cell-name">
        <Thumb item={item} />
        {item.preview === "ready" && <KindIcon kind={item.kind} />}
        <span className="name" title={item.name}>
          {item.name}
        </span>
        <StateMark item={item} />
      </span>
      <span>{item.format}</span>
      <span>{content(item)}</span>
      <span title={item.crs_name ?? undefined}>{crsLabel(item)}</span>
      <span className="keep-end" title={folder}>
        <bdi>{folder}</bdi>
      </span>
      <span className="right">{fileSize(item.size)}</span>
      <span className="right">{day(item.modified_at)}</span>
    </div>
  );
}
