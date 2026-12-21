import { type PointerEvent as ReactPointerEvent, useEffect, useRef, useState } from "react";
import { en } from "../i18n/en";
import {
  changeFrame,
  type MapDocument,
  type MapFrame,
  moveElement,
  panned,
  removeElement,
  zoomed,
} from "./document";
import type { Chosen } from "./MapEditor";
import { type FramePicture, type PageLayout, useFramePicture, usePageLayout } from "./queries";

const t = en.composer;
const ROOM = 24; // pixels around the page

interface Props {
  uid: string;
  name: string;
  doc: MapDocument;
  chosen: Chosen;
  onChoose: (chosen: Chosen) => void;
  onChange: (doc: MapDocument) => void;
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
  const layout = usePageLayout(doc);
  const { width, height, margin, background } = doc.page;
  const zoom = Math.max(
    0.2,
    Math.min((room.width - 2 * ROOM) / width, (room.height - 2 * ROOM) / height),
  ); // pixels for a millimetre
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
              isChosen={chosen?.kind === "frame" && chosen.id === frame.id}
              onChoose={() => onChoose({ kind: "frame", id: frame.id })}
              onChange={onChange}
              onPicture={onPicture}
            />
          ))}
          {layout.data?.elements.map((part) => {
            const element = doc.elements.find((one) => one.id === part.id);
            if (!element || !part.svg) return null;
            return (
              <ElementView
                key={part.id}
                id={part.id}
                label={t.elementKinds[element.kind]}
                svg={part.svg}
                box={part}
                zoom={zoom}
                isChosen={chosen?.kind === "element" && chosen.id === part.id}
                onChoose={() => onChoose({ kind: "element", id: part.id })}
                onMove={(right, down) => onChange(moveElement(doc, part.id, right, down))}
                onRemove={() => {
                  onChange(removeElement(doc, part.id));
                  onChoose(null);
                }}
              />
            );
          })}
        </div>
      )}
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
  onChoose: () => void;
  onChange: (doc: MapDocument) => void;
  onPicture: (frame: string, picture: FramePicture) => void;
}) {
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
    onChange(changeFrame(doc, frame.id, panned(frame, right, down, north)));
  const { shift, handlers } = useDrag(zoom, pan);
  const element = useRef<HTMLDivElement>(null);
  const zoomRef = useRef({ doc, frame, onChange });
  zoomRef.current = { doc, frame, onChange };
  useEffect(() => {
    const { current } = element;
    if (!current) return;
    const wheel = (event: WheelEvent) => {
      event.preventDefault();
      const now = zoomRef.current;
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
        aria-label={t.mapOnPage}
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
            onChange(changeFrame(doc, frame.id, { scale: zoomed(frame.scale, event.key === "+") }));
          else if (event.key === "Enter" || event.key === " ") onChoose();
          else return;
          event.preventDefault();
        }}
        {...handlers}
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
      {/* Beside the map, not in it: its name must say everything that it shows. */}
      <span className="frame-note" style={where} aria-live="polite">
        {picture.isFetching && <span className="drawing">{t.drawing}</span>}
        {picture.error && <span className="bad drawing">{picture.error.message}</span>}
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
  onMove,
  onRemove,
}: {
  id: string;
  label: string;
  svg: string;
  box: Box;
  zoom: number;
  isChosen: boolean;
  onChoose: () => void;
  onMove: (right: number, down: number) => void;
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
        if (move) onMove(move[0], move[1]);
        else if (event.key === "Delete") onRemove();
        else return;
        event.preventDefault();
      }}
      {...handlers}
    >
      <img
        src={`data:image/svg+xml;charset=utf-8,${encodeURIComponent(svg)}`}
        alt=""
        draggable={false}
      />
    </button>
  );
}
