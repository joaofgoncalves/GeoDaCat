import { useVirtualizer } from "@tanstack/react-virtual";
import { ArrowDown, ArrowUp } from "lucide-react";
import {
  type CSSProperties,
  type DragEvent,
  type MouseEvent,
  useEffect,
  useLayoutEffect,
  useRef,
} from "react";
import type { Item, SortKey } from "../api/client";
import { useResults } from "../api/queries";
import { content, crsLabel, day, fileSize, hasTable, moment, shownName } from "../format";
import { en } from "../i18n/en";
import { useAccess, useFolderText } from "../network/access";
import { dragDatasets } from "../organise/drag";
import { setHovered, useIsHovered } from "../state/hover";
import { isMarked, sortOf, useAppState } from "../state/state";
import { Hint } from "../ui/Hint";
import { KindIcon } from "../ui/KindIcon";
import { stored } from "../ui/stored";
import { useWidth } from "../ui/useWidth";
import { PickBox } from "./PickBox";
import { StateMark } from "./StateMark";
import { TagMarks } from "./TagMarks";
import { Thumb } from "./Thumb";
import { type ListProps, optionId, useListKeys, usePicking, useScrollReset } from "./useList";

const ROW = 38;
const COMPACT_ROW = 25;
/** More rows at a time, without pictures. */
export const compactRows = stored("geodacat.compactRows", false);
const t = en.results.columns;

interface TableColumn {
  key: keyof typeof t;
  width: string;
  sort?: SortKey;
  right?: boolean;
  /** Shown only when the table is at least this wide, in pixels. */
  from?: number;
  /** Shown only when some of the results have it. The name of a filter. */
  when?: "month" | "cloud";
  /** Needs this much more when the date of recording is shown, which says more. */
  later?: number;
  /** Gives its place to the date of recording. */
  unless?: "month";
}

const COLUMNS: TableColumn[] = [
  { key: "name", sort: "name", width: "minmax(150px, 2.2fr)" },
  { key: "format", sort: "format", width: "minmax(78px, 0.7fr)" },
  { key: "content", width: "minmax(118px, 1.1fr)" },
  { key: "crs", sort: "crs", width: "minmax(74px, 0.6fr)" },
  { key: "theme", width: "minmax(84px, 0.8fr)", from: 940 },
  { key: "year", sort: "year", width: "40px", right: true, from: 1000, unless: "month" },
  { key: "acquired", sort: "acquired", width: "82px", right: true, from: 760, when: "month" },
  { key: "cloud", sort: "cloud", width: "48px", right: true, from: 860, when: "cloud" },
  { key: "folder", sort: "folder", width: "minmax(80px, 1.5fr)" },
  { key: "size", sort: "size", right: true, width: "54px" },
  { key: "modified", sort: "modified", right: true, width: "78px", later: 1000 },
];

export function Table(props: ListProps) {
  const { total, row, onRange } = props;
  const [state, dispatch] = useAppState();
  const scroller = useRef<HTMLDivElement>(null);
  const compact = compactRows.use();
  const width = useWidth(scroller);
  const { facets } = useResults(0, 0);
  const has = (facet: "month" | "cloud") => facets?.[facet]?.some(({ value }) => value !== "");
  const columns = COLUMNS.filter(
    ({ from = 0, later = 0, when, unless }) =>
      width >= (has("month") ? Math.max(from, later) : from) &&
      (!when || has(when)) &&
      !(unless && has(unless)),
  );
  const list = useVirtualizer({
    count: total,
    getScrollElement: () => scroller.current,
    estimateSize: () => (compact ? COMPACT_ROW : ROW),
    overscan: 12,
    scrollPaddingStart: 28,
  });
  // The heights of the rows depend on the choice.
  useLayoutEffect(() => list.measure(), [compact, list]);
  const rows = list.getVirtualItems();
  const first = rows[0]?.index ?? 0;
  const last = rows.at(-1)?.index ?? 0;
  useEffect(() => onRange(first, last), [first, last, onRange]);
  useScrollReset(scroller);
  const picking = usePicking(props);
  const scrollTo = (index: number) => list.scrollToIndex(index);
  const onKeyDown = useListKeys(props, picking, { first, last }, scrollTo);
  const { may_change } = useAccess();
  const anyMarked = state.allMarked || state.marked.size > 0;

  return (
    <div
      className={compact ? "table compact" : "table"}
      ref={scroller}
      style={{ "--columns": columns.map((column) => column.width).join(" ") } as CSSProperties}
    >
      <div className="table-head">
        <input
          type="checkbox"
          className="pick"
          aria-label={en.selection.everything}
          title={en.selection.everything}
          checked={state.allMarked && state.spared.size === 0}
          onChange={() => dispatch({ do: anyMarked ? "unmark" : "markAll" })}
        />
        {columns.map(({ key, sort, right }) => (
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
            {key === "theme" && (
              <Hint label={en.themes.general}>
                <p>{en.themes.generalText}</p>
              </Hint>
            )}
          </span>
        ))}
      </div>
      <div
        className={anyMarked ? "table-body picking" : "table-body"}
        role="listbox"
        tabIndex={0}
        aria-multiselectable="true"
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
              columns={columns}
              top={start}
              selected={item.uid === state.selected}
              marked={isMarked(state, item.uid)}
              onSelect={(event) => picking.onClick(event, item, index)}
              onMark={() => picking.toggle(item, index)}
              onDrag={
                may_change ? (event) => dragDatasets(event, state, item.uid, total) : undefined
              }
              onOpen={() =>
                hasTable(item) && dispatch({ do: "openTable", uid: item.uid, name: item.name })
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
  columns: TableColumn[];
  top: number;
  selected: boolean;
  marked: boolean;
  onSelect: (event: MouseEvent) => void;
  onMark: () => void;
  onDrag?: (event: DragEvent) => void;
  onOpen: () => void;
}

function TableRow({ item, columns, top, selected, marked, ...on }: RowProps) {
  const isShown = (key: TableColumn["key"]) => columns.some((column) => column.key === key);
  const hover = useIsHovered(item.uid);
  const compact = compactRows.use();
  const folder = useFolderText()(item);
  return (
    // biome-ignore lint/a11y/useKeyWithClickEvents: the list handles the keys for all its rows
    <div
      id={optionId(item.uid)}
      role="option"
      tabIndex={-1}
      aria-selected={selected || marked}
      aria-checked={marked}
      className={`table-row${hover ? " hover" : ""}${marked ? " marked" : ""}${
        selected ? " selected" : ""
      }${item.state === "missing" ? " faded" : ""}`}
      style={{ transform: `translateY(${top}px)` }}
      draggable={on.onDrag !== undefined}
      onDragStart={on.onDrag}
      onClick={on.onSelect}
      onDoubleClick={on.onOpen}
      onMouseEnter={() => setHovered(item.uid)}
    >
      <PickBox marked={marked} onMark={on.onMark} />
      <span className="cell-name">
        {!compact && <Thumb item={item} />}
        {(compact || item.preview === "ready") && <KindIcon kind={item.kind} />}
        <span className="lines-of-name">
          <span className="name" title={item.title ? `${item.title} (${item.name})` : item.name}>
            {shownName(item)}
          </span>
          <TagMarks tags={item.tags} />
        </span>
        <StateMark item={item} />
      </span>
      <span>{item.format}</span>
      <span>{content(item)}</span>
      <span title={item.crs_name ?? undefined}>{crsLabel(item)}</span>
      {isShown("theme") && <ThemeCell item={item} />}
      {isShown("year") && <span className="right">{item.year}</span>}
      {isShown("acquired") && (
        <span className="right" title={item.acquired ? moment(item.acquired) : undefined}>
          {item.acquired ? day(item.acquired.slice(0, 10)) : item.year}
        </span>
      )}
      {isShown("cloud") && (
        <span className="right">{item.cloud !== null && `${Math.round(item.cloud)}%`}</span>
      )}
      <span className="keep-end" title={folder}>
        <bdi>{folder}</bdi>
      </span>
      <span className="right">{item.size > 0 && fileSize(item.size)}</span>
      {isShown("modified") && <span className="right">{day(item.modified_at)}</span>}
    </div>
  );
}

/** A doubtful guess has a question mark, so that nobody takes it for a fact. */
function ThemeCell({ item }: { item: Item }) {
  if (!item.theme) return <span />;
  if (item.theme_certainty !== "unsure") return <span title={item.theme}>{item.theme}</span>;
  return (
    <span className="doubtful" title={en.themes.doubtful(item.theme)}>
      {item.theme}?
    </span>
  );
}
