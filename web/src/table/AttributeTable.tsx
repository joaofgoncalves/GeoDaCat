import { useVirtualizer } from "@tanstack/react-virtual";
import { ArrowDown, ArrowUp, Search, X } from "lucide-react";
import { type KeyboardEvent, useEffect, useMemo, useRef, useState } from "react";
import type { Cell, Column, Row } from "../api/client";
import { type RowOrder, useRowShape, useRows } from "../api/queries";
import { en, number } from "../i18n/en";
import { boundsOfShape } from "../map/draw";
import { useShowOnMap } from "../shell/layout";
import { useAppState } from "../state/state";
import { ColumnSummary } from "./ColumnSummary";
import { show } from "./show";

const t = en.table;
const ROW = 26;
const HEAD = 28;
const NUMBERS = 64; // width of the column with the row numbers
const LETTER = 7.3; // typical width in pixels
const PAUSE = 350; // milliseconds without typing before the table is searched

export function AttributeTable({ uid }: { uid: string }) {
  const [state, dispatch] = useAppState();
  const [order, setOrder] = useState<RowOrder>({ sort: null, descending: false, text: "" });
  const [text, setText] = useState("");
  const [range, setRange] = useState({ first: 0, last: 60 });
  const { head, row, waiting, error } = useRows(uid, order, range.first, range.last);
  const chosen = state.table?.row ?? null;
  const zoomTo = useRef<number | null>(null);
  const shape = useRowShape();
  const showOnMap = useShowOnMap();

  useEffect(() => {
    const timer = setTimeout(
      () => setOrder((old) => (old.text === text ? old : { ...old, text })),
      PAUSE,
    );
    return () => clearTimeout(timer);
  }, [text]);

  // A double-click may come before the shape has arrived.
  useEffect(() => {
    if (zoomTo.current === null || zoomTo.current !== chosen || !shape) return;
    const bounds = boundsOfShape(shape);
    if (bounds) showOnMap?.(bounds);
    zoomTo.current = null;
  }, [shape, chosen, showOnMap]);

  const sortBy = (column: number) =>
    setOrder((old) => {
      if (old.sort !== column) return { ...old, sort: column, descending: false };
      // Third click: back to the order in the file.
      return old.descending
        ? { ...old, sort: null, descending: false }
        : { ...old, descending: true };
    });
  const choose = (fid: number, zoom: boolean) => {
    if (zoom) {
      const bounds = chosen === fid && shape ? boundsOfShape(shape) : null;
      if (bounds) showOnMap?.(bounds);
      else zoomTo.current = fid;
    }
    dispatch({ do: "row", fid });
  };

  return (
    <section className="attribute-table" aria-label={state.table?.name} aria-busy={waiting}>
      <header className="results-head">
        <div className="search">
          <Search size={14} />
          <input
            type="search"
            value={text}
            placeholder={t.filter}
            aria-label={t.filter}
            spellCheck={false}
            onChange={(event) => setText(event.target.value)}
          />
          {text && (
            <button
              type="button"
              className="icon-button"
              aria-label={t.clear}
              onClick={() => setText("")}
            >
              <X size={13} />
            </button>
          )}
        </div>
        <p className="quiet" aria-live="polite">
          {head && (waiting ? t.working : t.rows(head.total))}
        </p>
        <span className="spacer" />
        {head?.has_shapes && showOnMap && <p className="quiet table-tip">{t.hint}</p>}
      </header>
      {error ? (
        <p className="bad pad" role="alert">
          {error.message}
        </p>
      ) : !head ? (
        <p className="quiet pad">{t.loading}</p>
      ) : (
        <>
          {head.partial && <p className="notice">{t.partial}</p>}
          {head.total === 0 ? (
            <p className="nothing">{order.text ? t.none : t.empty}</p>
          ) : (
            <Grid
              uid={uid}
              columns={head.columns}
              total={head.total}
              row={row}
              order={order}
              chosen={chosen}
              onSort={sortBy}
              onChoose={choose}
              onRange={(first, last) =>
                setRange((old) =>
                  old.first === first && old.last === last ? old : { first, last },
                )
              }
            />
          )}
        </>
      )}
    </section>
  );
}

interface GridProps {
  uid: string;
  columns: Column[];
  total: number;
  row: (index: number) => Row | undefined;
  order: RowOrder;
  chosen: number | null;
  onSort: (column: number) => void;
  onChoose: (fid: number, zoom: boolean) => void;
  onRange: (first: number, last: number) => void;
}

/** Wide enough for the first rows, so that columns do not jump while scrolling. */
function widthOf(column: Column, index: number, rows: (Row | undefined)[]): number {
  const longest = Math.max(
    column.name.length + 5,
    ...rows.map((row) => show(row?.cells[index] ?? null).length),
  );
  return Math.min(340, Math.max(70, longest * LETTER + 22));
}

function Grid(props: GridProps) {
  const { uid, columns, total, row, order, chosen, onSort, onChoose, onRange } = props;
  const scroller = useRef<HTMLDivElement>(null);
  const measured = useRef<number[] | null>(null);
  if (!measured.current && row(0)) {
    const first = Array.from({ length: 40 }, (_, i) => row(i));
    measured.current = columns.map((column, i) => widthOf(column, i, first));
  }
  const down = useVirtualizer({
    count: total,
    getScrollElement: () => scroller.current,
    estimateSize: () => ROW,
    overscan: 14,
    scrollPaddingStart: HEAD,
  });
  const across = useVirtualizer({
    horizontal: true,
    count: columns.length,
    getScrollElement: () => scroller.current,
    estimateSize: (index) => measured.current?.[index] ?? 120,
    overscan: 3,
    paddingStart: NUMBERS,
  });
  const rows = down.getVirtualItems();
  const cells = across.getVirtualItems();
  const first = rows[0]?.index ?? 0;
  const last = rows.at(-1)?.index ?? 0;
  useEffect(() => onRange(first, last));
  const asked = useMemo(() => JSON.stringify(order), [order]);
  useEffect(() => {
    if (asked) scroller.current?.scrollTo({ top: 0 });
  }, [asked]);

  const onKeyDown = (event: KeyboardEvent) => {
    const step = { ArrowDown: 1, ArrowUp: -1 }[event.key];
    if (!step) return;
    event.preventDefault();
    let at = first - 1;
    for (let i = first; i <= last; i++) if (row(i)?.fid === chosen) at = i;
    const next = Math.min(total - 1, Math.max(0, at + step));
    down.scrollToIndex(next);
    const target = row(next);
    if (target) onChoose(target.fid, false);
  };

  const width = across.getTotalSize();
  return (
    <div className="grid-scroller" ref={scroller}>
      <div
        className="grid"
        role="grid"
        tabIndex={0}
        aria-rowcount={total}
        aria-colcount={columns.length}
        style={{ width, height: down.getTotalSize() + HEAD }}
        onKeyDown={onKeyDown}
      >
        <div className="grid-head" role="row" tabIndex={-1} style={{ width }}>
          <span className="grid-number" />
          {cells.map(({ index, start, size }) => {
            const column = columns[index];
            if (!column) return null;
            const sorted = order.sort === index;
            return (
              <div
                key={column.name}
                role="columnheader"
                tabIndex={-1}
                aria-sort={sorted ? (order.descending ? "descending" : "ascending") : "none"}
                className={column.kind === "number" ? "right" : undefined}
                style={{ left: start, width: size }}
              >
                <button
                  type="button"
                  title={column.alias ?? column.name}
                  onClick={() => onSort(index)}
                >
                  <span className="name">{column.name}</span>
                  {sorted && (order.descending ? <ArrowDown size={12} /> : <ArrowUp size={12} />)}
                </button>
                <ColumnSummary uid={uid} index={index} column={column} />
              </div>
            );
          })}
        </div>
        {rows.map(({ index, start }) => {
          const data = row(index);
          const selected = data !== undefined && data.fid === chosen;
          return (
            // biome-ignore lint/a11y/useKeyWithClickEvents: the grid handles the keys for all rows
            <div
              key={index}
              role="row"
              tabIndex={-1}
              aria-rowindex={index + 1}
              aria-selected={selected}
              className="grid-row"
              style={{ width, transform: `translateY(${start + HEAD}px)` }}
              onClick={() => data && onChoose(data.fid, false)}
              onDoubleClick={() => data && onChoose(data.fid, true)}
            >
              <span className="grid-number">{number(index + 1)}</span>
              {data &&
                cells.map(({ index: at, start: left, size }) => {
                  const value = data.cells[at] ?? null;
                  const shown = show(value);
                  return (
                    <span
                      key={at}
                      role="gridcell"
                      tabIndex={-1}
                      title={shown.length * LETTER > size ? shown : undefined}
                      className={cellClass(value)}
                      style={{ left, width: size }}
                    >
                      {shown}
                    </span>
                  );
                })}
            </div>
          );
        })}
      </div>
    </div>
  );
}

const cellClass = (value: Cell) =>
  value === null ? "no-value" : typeof value === "number" ? "right" : undefined;
