import {
  Fragment,
  type PointerEvent as ReactPointerEvent,
  useEffect,
  useRef,
  useState,
} from "react";
import { en } from "../i18n/en";
import { type MapDocument, removeElement } from "./document";
import { type Chosen, selectItem } from "./MapEditor";
import { DetailArea } from "./page/DetailArea";
import { type Box, boxOf, FrameView } from "./page/FrameView";
import { arrange } from "./page/position";
import { useSteering } from "./page/steering";
import { type FramePicture, usePageLayout } from "./queries";
import { ZoomBar } from "./ZoomBar";

const t = en.composer;
const BAR = 34; // pixels of the zoom bar below the page
const ROOM = 24; // pixels around the page

interface Props {
  uid: string;
  name: string;
  doc: MapDocument;
  chosen: Chosen;
  pictures: Record<string, FramePicture>;
  onChoose: (chosen: Chosen) => void;
  /** Missing for those who may only look. */
  onChange?: (doc: MapDocument) => void;
  onPicture: (frame: string, picture: FramePicture) => void;
}

/** The page as it will be printed. Everything on it is drawn by the server (ADR 14). */
export function PageView(props: Props) {
  const { uid, name, doc, chosen, pictures, onChoose, onChange, onPicture } = props;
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
  const steering = useSteering(doc, onChange);
  const { now } = steering;
  const layout = usePageLayout(steering.asked, name);
  const selected = chosen?.group ?? (chosen ? [chosen.id] : []);
  const { width, height, margin, background } = doc.page;
  const zoom = Math.max(
    0.2,
    Math.min((room.width - 2 * ROOM) / width, (room.height - 2 * ROOM - BAR) / height),
  ); // pixels for a millimetre
  const zoomable =
    now.frames.find((one) => one.id === chosen?.id && one.role !== "locator") ??
    now.frames.find((one) => one.role === "map");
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
          {now.frames.map((frame) => (
            <Fragment key={frame.id}>
              <FrameView
                uid={uid}
                steering={steering}
                frame={frame}
                layout={layout.data}
                shown={pictures[frame.id]}
                zoom={zoom}
                isChosen={selected.includes(frame.id)}
                mayChange={onChange !== undefined}
                onChoose={(e) => onChoose(selectItem(chosen, "frame", frame.id, e.shiftKey))}
                onPicture={onPicture}
              />
              {onChange &&
                now.frames.map((detail) => {
                  const drawn = { parent: pictures[frame.id], detail: pictures[detail.id] };
                  if (detail.role !== "detail" || detail.parent !== frame.id) return null;
                  if (!drawn.parent || !drawn.detail) return null;
                  return (
                    <DetailArea
                      key={detail.id}
                      steering={steering}
                      parent={frame}
                      detail={detail}
                      box={boxOf(now, frame, layout.data)}
                      drawn={{ parent: drawn.parent, detail: drawn.detail }}
                      zoom={zoom}
                      isChosen={selected.includes(detail.id)}
                      onChoose={() => onChoose({ kind: "frame", id: detail.id })}
                    />
                  );
                })}
            </Fragment>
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
      {zoomable && onChange && (
        <ZoomBar
          steering={steering}
          frame={zoomable}
          onChange={onChange}
          onChoose={(id) => onChoose({ kind: "frame", id })}
        />
      )}
      {layout.error && (
        <p className="bad page-problem" role="alert">
          {layout.error.message}
        </p>
      )}
    </section>
  );
}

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
