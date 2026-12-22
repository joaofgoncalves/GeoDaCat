import { type PointerEvent as ReactPointerEvent, useEffect, useRef, useState } from "react";
import { en } from "../i18n/en";
import {
  changeFrame,
  type MapDocument,
  type MapFrame,
  panned,
  removeElement,
  zoomed,
} from "./document";
import { type Chosen, selectItem } from "./MapEditor";
import { arrange } from "./page/position";
import { type FramePicture, type PageLayout, useFramePicture, usePageLayout } from "./queries";
import { ZoomBar } from "./ZoomBar";

const t = en.composer;
const BAR = 34; // pixels of the zoom bar below the page
const ROOM = 24; // pixels around the page

interface Props {
  uid: string;
  name: string;
  doc: MapDocument;
  chosen: Chosen;
  onChoose: (chosen: Chosen) => void;
  /** Missing for those who may only look. */
  onChange?: (doc: MapDocument) => void;
  onPicture: (frame: string, picture: FramePicture) => void;
}

/** The page as it will be printed. Everything on it is drawn by the server (ADR 14). */
export function PageView({ uid, name, doc, chosen, onChoose, onChange, onPicture }: Props) {
  const outer = useRef<HTMLDivElement>(null);
  const [room, setRoom] = useState({ width: 0, height: 0 });
  useEffect(() => {
    const { current } = outer;
    if (!current) return;
    const measure = () => setRoom({ width: current.clientWidth, height: current.clientHeight });
    measure();
    const observer = new ResizeObserver(measure);
    observer.observe(current);
    return () => observer.disconnect();
  }, []);
  const layout = usePageLayout(doc, name);
  const selected = chosen?.group ?? (chosen ? [chosen.id] : []);
  const { width, height, margin, background } = doc.page;
  const zoom = Math.max(
    0.2,
    Math.min((room.width - 2 * ROOM) / width, (room.height - 2 * ROOM - BAR) / height),
  ); // pixels for a millimetre
  const zoomable =
    doc.frames.find((one) => one.id === chosen?.id && one.role !== "locator") ??
    doc.frames.find((one) => one.role === "map");
  return (
    <section className="page-view" ref={outer} aria-label={t.pageView(name)}>
      {room.width > 0 && (
        <div
          className="page"
          style={{
            width: width * zoom,
            height: height * zoom,
            background: background ?? undefined,
          }}
          onPointerDown={(event) => event.target === event.currentTarget && onChoose(null)}
        >
          <div
            className="page-margin"
            aria-hidden="true"
            style={{
              left: margin * zoom,
              top: margin * zoom,
              width: (width - 2 * margin) * zoom,
              height: (height - 2 * margin) * zoom,
            }}
          />
          {doc.frames.map((frame) => (
            <FrameView
              key={frame.id}
              uid={uid}
              doc={doc}
              frame={frame}
              layout={layout.data}
              zoom={zoom}
              isChosen={selected.includes(frame.id)}
              onChoose={(e) => onChoose(selectItem(chosen, "frame", frame.id, e.shiftKey))}
              onChange={onChange}
              onPicture={onPicture}
            />
          ))}
          {layout.data?.elements.map((part) => {
            const element = doc.elements.find((one) => one.id === part.id);
            if (!part.svg) return null;
            if (!element)
              return (
                <img
                  key={part.id}
                  alt={t.elementKinds.credits}
                  draggable={false}
                  src={`data:image/svg+xml;charset=utf-8,${encodeURIComponent(part.svg)}`}
                  style={{
                    position: "absolute",
                    pointerEvents: "none",
                    left: part.x * zoom,
                    top: part.y * zoom,
                    width: part.width * zoom,
                    height: part.height * zoom,
                  }}
                />
              );
            return (
              <ElementView
                key={part.id}
                id={part.id}
                label={t.elementKinds[element.kind]}
                svg={part.svg}
                box={part}
                zoom={zoom}
                isChosen={selected.includes(part.id)}
                onChoose={(e) => onChoose(selectItem(chosen, "element", part.id, e.shiftKey))}
                locked={element.locked || !onChange}
                onMove={(right, down, keyboard) => {
                  if (layout.data && onChange)
                    onChange(
                      arrange(
                        doc,
                        layout.data,
                        selected.includes(part.id) ? selected : [part.id],
                        right,
                        down,
                        keyboard ? 0 : 5 / zoom,
                      ),
                    );
                }}
                onRemove={() => {
                  onChange?.(removeElement(doc, part.id));
                  onChoose(null);
                }}
              />
            );
          })}
          {chosen &&
            onChange &&
            layout.data &&
            [...layout.data.frames, ...layout.data.elements]
              .filter(
                (p) =>
                  p.id === chosen.id &&
                  ![...doc.frames, ...doc.elements].some((e) => e.id === p.id && e.locked),
              )
              .map((p) =>
                [false, true].map((resize) => (
                  <Handle
                    key={p.id + String(resize)}
                    zoom={zoom}
                    box={p}
                    resize={resize}
                    apply={(x, y, keys) => {
                      if (layout.data)
                        onChange(
                          arrange(doc, layout.data, selected, x, y, keys ? 0 : 5 / zoom, resize),
                        );
                    }}
                  />
                )),
              )}
        </div>
      )}
      {zoomable && onChange && <ZoomBar doc={doc} frame={zoomable} onChange={onChange} />}
      {layout.error && (
        <p className="bad page-problem" role="alert">
          {layout.error.message}
        </p>
      )}
    </section>
  );
}

type Box = { x: number; y: number; width: number; height: number };

/** A drag in pixels, given back in millimetres when it ends. */
function useDrag(zoom: number, onEnd: (right: number, down: number) => void) {
  const [shift, setShift] = useState<{ x: number; y: number } | null>(null);
  const start = useRef<{ x: number; y: number } | null>(null);
  const handlers = {
    onPointerDown: (event: ReactPointerEvent<HTMLElement>) => {
      if (event.button !== 0) return;
      event.currentTarget.setPointerCapture(event.pointerId);
      start.current = { x: event.clientX, y: event.clientY };
    },
    onPointerMove: (event: ReactPointerEvent<HTMLElement>) => {
      if (!start.current) return;
      setShift({ x: event.clientX - start.current.x, y: event.clientY - start.current.y });
    },
    onPointerCancel: () => {
      start.current = null;
      setShift(null);
    },
    onPointerUp: (event: ReactPointerEvent<HTMLElement>) => {
      if (!start.current) return;
      const moved = { x: event.clientX - start.current.x, y: event.clientY - start.current.y };
      start.current = null;
      setShift(null);
      if (Math.hypot(moved.x, moved.y) > 2) onEnd(moved.x / zoom, moved.y / zoom);
    },
  };
  return { shift, handlers };
}

function FrameView({
  uid,
  doc,
  frame,
  layout,
  zoom,
  isChosen,
  onChoose,
  onChange,
  onPicture,
}: {
  uid: string;
  doc: MapDocument;
  frame: MapFrame;
  layout: PageLayout | undefined;
  zoom: number;
  isChosen: boolean;
  onChoose: (e: { shiftKey: boolean }) => void;
  onChange?: (doc: MapDocument) => void;
  onPicture: (frame: string, picture: FramePicture) => void;
}) {
  const grid = layout?.grids[frame.id];
  const placed: Box = layout?.frames.find((one) => one.id === frame.id) ?? {
    x: doc.page.margin + frame.box.dx,
    y: doc.page.margin + frame.box.dy,
    width: frame.box.width,
    height: frame.box.height,
  };
  const pixels = placed.width * zoom * (window.devicePixelRatio || 1);
  const picture = useFramePicture(uid, doc, frame, pixels);
  const [shown, setShown] = useState<FramePicture | null>(null);
  useEffect(() => {
    const found = picture.data;
    if (found?.image) {
      setShown(found);
      onPicture(frame.id, found);
    }
  }, [picture.data, frame.id, onPicture]);
  const north = shown?.north ?? 0;
  const pan = (right: number, down: number) =>
    onChange?.(changeFrame(doc, frame.id, panned(frame, right, down, north)));
  const { shift, handlers } = useDrag(zoom, pan);
  const element = useRef<HTMLDivElement>(null);
  const zoomRef = useRef({ doc, frame, onChange });
  zoomRef.current = { doc, frame, onChange };
  useEffect(() => {
    const { current } = element;
    if (!current) return;
    const wheel = (event: WheelEvent) => {
      const now = zoomRef.current;
      if (!now.onChange || now.frame.lock_scale || event.ctrlKey) return;
      event.preventDefault();
      const scale = zoomed(now.frame.scale, event.deltaY < 0);
      now.onChange(changeFrame(now.doc, now.frame.id, { scale }));
    };
    current.addEventListener("wheel", wheel, { passive: false });
    return () => current.removeEventListener("wheel", wheel);
  }, []);
  const where = {
    left: placed.x * zoom,
    top: placed.y * zoom,
    width: placed.width * zoom,
    height: placed.height * zoom,
  };
  return (
    <>
      {/* biome-ignore lint/a11y/useSemanticElements: a map that is moved by dragging and by keys */}
      <div
        ref={element}
        role="button"
        tabIndex={0}
        aria-label={
          frame.role === "map"
            ? frame.letter
              ? t.panelLabel(frame.letter)
              : t.mapOnPage
            : t.mapRoles[frame.role]
        }
        data-map-frame={frame.id}
        aria-pressed={isChosen}
        aria-busy={picture.isFetching}
        className={isChosen ? "page-frame chosen" : "page-frame"}
        style={where}
        onClick={onChoose}
        onKeyDown={(event) => {
          const steps: Record<string, [number, number]> = {
            ArrowLeft: [5, 0],
            ArrowRight: [-5, 0],
            ArrowUp: [0, 5],
            ArrowDown: [0, -5],
          };
          const step = steps[event.key];
          if (step) pan(step[0], step[1]);
          else if (event.key === "+" || event.key === "-")
            onChange?.(
              changeFrame(doc, frame.id, { scale: zoomed(frame.scale, event.key === "+") }),
            );
          else if (event.key === "Enter" || event.key === " ") onChoose(event);
          else return;
          event.preventDefault();
        }}
        {...(!onChange || frame.lock_centre || frame.role === "locator" ? {} : handlers)}
      >
        {shown?.image && (
          <img
            src={`data:image/webp;base64,${shown.image}`}
            alt=""
            draggable={false}
            style={shift ? { transform: `translate(${shift.x}px, ${shift.y}px)` } : undefined}
          />
        )}
      </div>
      {grid?.svg && (
        <img
          className="coordinate-grid"
          alt=""
          draggable={false}
          src={`data:image/svg+xml;charset=utf-8,${encodeURIComponent(grid.svg)}`}
          style={{
            position: "absolute",
            pointerEvents: "none",
            left: grid.x * zoom,
            top: grid.y * zoom,
            width: grid.width * zoom,
            height: grid.height * zoom,
          }}
        />
      )}
      {/* Beside the map, not in it: its name must say everything that it shows. */}
      <span className="frame-note" style={where} aria-live="polite">
        {picture.isFetching && <span className="drawing">{t.drawing}</span>}
        {picture.error && !picture.isFetching && (
          <span className="bad drawing">{picture.error.message}</span>
        )}
      </span>
    </>
  );
}

function ElementView({
  id,
  label,
  svg,
  box,
  zoom,
  isChosen,
  onChoose,
  locked,
  onMove,
  onRemove,
}: {
  id: string;
  label: string;
  svg: string;
  box: Box;
  zoom: number;
  isChosen: boolean;
  onChoose: (e: { shiftKey: boolean }) => void;
  locked: boolean;
  onMove: (right: number, down: number, keyboard?: boolean) => void;
  onRemove: () => void;
}) {
  const { shift, handlers } = useDrag(zoom, onMove);
  return (
    <button
      type="button"
      data-element={id}
      className={isChosen ? "page-element chosen" : "page-element"}
      aria-label={label}
      aria-pressed={isChosen}
      title={t.moveHint}
      style={{
        left: box.x * zoom,
        top: box.y * zoom,
        width: box.width * zoom,
        height: box.height * zoom,
        transform: shift ? `translate(${shift.x}px, ${shift.y}px)` : undefined,
      }}
      onClick={onChoose}
      onKeyDown={(event) => {
        const step = event.shiftKey ? 10 : 1;
        const moves: Record<string, [number, number]> = {
          ArrowLeft: [-step, 0],
          ArrowRight: [step, 0],
          ArrowUp: [0, -step],
          ArrowDown: [0, step],
        };
        const move = moves[event.key];
        if (locked) return;
        if (move) onMove(move[0], move[1], true);
        else if (event.key === "Delete") onRemove();
        else return;
        event.preventDefault();
      }}
      {...(locked ? {} : handlers)}
    >
      <img
        src={`data:image/svg+xml;charset=utf-8,${encodeURIComponent(svg)}`}
        alt=""
        draggable={false}
      />
    </button>
  );
}

function Handle({
  zoom,
  box,
  resize,
  apply,
}: {
  zoom: number;
  box: Box;
  resize: boolean;
  apply: (dx: number, dy: number, keys?: boolean) => void;
}) {
  const { handlers, shift } = useDrag(zoom, apply);
  const label = resize ? t.resizeItem : t.moveItem;
  return (
    <button
      type="button"
      className="page-handle"
      aria-label={label}
      title={label}
      style={{
        left: (box.x + (resize ? box.width : 0)) * zoom + (shift?.x ?? 0),
        top: (box.y + (resize ? box.height : 0)) * zoom + (shift?.y ?? 0),
        cursor: resize ? "nwse-resize" : "move",
      }}
      onKeyDown={(e) => {
        const step = e.shiftKey ? 10 : 1;
        const dx = e.key === "ArrowLeft" ? -step : e.key === "ArrowRight" ? step : 0;
        const dy = e.key === "ArrowUp" ? -step : e.key === "ArrowDown" ? step : 0;
        if (dx || dy) {
          e.preventDefault();
          apply(dx, dy, true);
        }
      }}
      {...handlers}
    >
      {resize ? "⤡" : "✥"}
    </button>
  );
}
