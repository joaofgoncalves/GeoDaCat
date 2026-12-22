import { type PointerEvent as ReactPointerEvent, useEffect, useRef } from "react";
import { en } from "../../i18n/en";
import { type MapDocument, type MapFrame, panned, zoomed } from "../document";
import { type FramePicture, type PageLayout, useFramePicture } from "../queries";
import { type Drawn, held, lieOf, type Point, type View } from "./ground";
import type { Steering } from "./steering";

const t = en.composer;
export type Box = { x: number; y: number; width: number; height: number };

/** From very large plans to the whole world on a small page. */
const within = (scale: number) => Math.max(50, Math.min(5e8, scale));

/** The view after a movement, also before there is a picture to measure on. */
function moved(drawn: Drawn | undefined, frame: MapFrame, view: View, from: Point, to: Point) {
  const exact = drawn && held(drawn, view, from, to);
  if (exact) return exact;
  const [right, down] = [to[0] - from[0], to[1] - from[1]];
  return { centre: panned({ ...frame, ...view }, right, down, 0).centre, scale: view.scale };
}

export function boxOf(doc: MapDocument, frame: MapFrame, layout: PageLayout | undefined): Box {
  return (
    layout?.frames.find((one) => one.id === frame.id) ?? {
      x: doc.page.margin + frame.box.dx,
      y: doc.page.margin + frame.box.dy,
      width: frame.box.width,
      height: frame.box.height,
    }
  );
}

interface Props {
  uid: string;
  steering: Steering;
  frame: MapFrame;
  layout: PageLayout | undefined;
  /** The last picture that has arrived. */
  shown: FramePicture | undefined;
  /** Pixels for a millimetre. */
  zoom: number;
  isChosen: boolean;
  mayChange: boolean;
  onChoose: (event: { shiftKey: boolean }) => void;
  onPicture: (frame: string, picture: FramePicture) => void;
}

/** One map of the page. It is moved with its last picture, until the next one is drawn. */
export function FrameView(props: Props) {
  const { uid, steering, frame, layout, shown, zoom, isChosen, mayChange, onChoose, onPicture } =
    props;
  const { asked, viewOf, show, done, drop } = steering;
  const placed = boxOf(asked, frame, layout);
  const pixels = placed.width * zoom * (window.devicePixelRatio || 1);
  const wanted = asked.frames.find((one) => one.id === frame.id) ?? frame;
  const picture = useFramePicture(uid, asked, wanted, pixels);
  useEffect(() => {
    const found = picture.data;
    if (!found?.image) return;
    let isWanted = true;
    const image = new Image();
    image.src = sourceOf(found);
    // Only then it can take the place of the old one without a gap.
    const ready = () => isWanted && onPicture(frame.id, found);
    image.decode().then(ready, ready);
    return () => {
      isWanted = false;
    };
  }, [picture.data, frame.id, onPicture]);

  const isLocator = frame.role === "locator"; // it follows its map
  const mayMove = mayChange && !frame.lock_centre && !isLocator;
  const mayZoom = mayChange && !frame.lock_scale && !isLocator;
  const element = useRef<HTMLDivElement>(null);
  /** Millimetres from the middle of the map. */
  const pointOf = (event: { clientX: number; clientY: number }): Point => {
    const box = element.current?.getBoundingClientRect();
    if (!box) return [0, 0];
    return [
      (event.clientX - box.left - box.width / 2) / zoom,
      (event.clientY - box.top - box.height / 2) / zoom,
    ];
  };
  const scaleTo = (scale: number, point: Point = [0, 0]) => {
    const view = viewOf(frame.id);
    if (!view || !mayZoom) return;
    const next = shown && mayMove ? held(shown, view, point, point, within(scale)) : null;
    show(frame.id, next ?? { ...view, scale: within(scale) });
  };

  const wheel = useRef<(event: WheelEvent) => void>(undefined);
  wheel.current = (event) => {
    if (!mayZoom) return;
    event.preventDefault();
    const pixelsOf = [1, 33, 400][event.deltaMode] ?? 1; // some mice count in lines
    // Two fingers on a touchpad arrive as a small turn of the wheel with Ctrl.
    const turn = event.deltaY * pixelsOf * (event.ctrlKey && Math.abs(event.deltaY) < 50 ? 6 : 1);
    const view = viewOf(frame.id);
    if (view)
      scaleTo(view.scale * Math.exp(Math.max(-240, Math.min(240, turn)) / 600), pointOf(event));
  };
  useEffect(() => {
    const { current } = element;
    const turned = (event: WheelEvent) => wheel.current?.(event);
    current?.addEventListener("wheel", turned, { passive: false }); // React's own are passive
    return () => current?.removeEventListener("wheel", turned);
  }, []);

  const start = useRef<{ point: Point; view: View; isDrag: boolean } | null>(null);
  const handlers = {
    onPointerDown: (event: ReactPointerEvent<HTMLElement>) => {
      const view = viewOf(frame.id);
      done(); // what the wheel has begun
      if (event.button !== 0 || !view) return;
      event.currentTarget.setPointerCapture(event.pointerId);
      start.current = { point: pointOf(event), view, isDrag: false };
    },
    onPointerMove: (event: ReactPointerEvent<HTMLElement>) => {
      const { current } = start;
      if (!current) return;
      const point = pointOf(event);
      const way = Math.hypot(point[0] - current.point[0], point[1] - current.point[1]);
      if (!current.isDrag && way * zoom < 3) return; // a click with an unsteady hand
      current.isDrag = true;
      show(frame.id, moved(shown, frame, current.view, current.point, point), true);
    },
    onPointerCancel: () => {
      start.current = null;
      drop();
    },
    onPointerUp: () => {
      if (start.current?.isDrag) done();
      start.current = null;
    },
  };

  const where = {
    left: placed.x * zoom,
    top: placed.y * zoom,
    width: placed.width * zoom,
    height: placed.height * zoom,
  };
  const grid = layout?.grids[frame.id];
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
          const step = event.shiftKey ? 20 : 5;
          const steps: Record<string, Point> = {
            ArrowLeft: [step, 0],
            ArrowRight: [-step, 0],
            ArrowUp: [0, step],
            ArrowDown: [0, -step],
          };
          const way = steps[event.key];
          const view = viewOf(frame.id);
          if (way && view && mayMove) show(frame.id, moved(shown, frame, view, [0, 0], way));
          else if ((event.key === "+" || event.key === "-") && view)
            scaleTo(zoomed(view.scale, event.key === "+"));
          else if (event.key === "Enter" || event.key === " ") onChoose(event);
          else if (!way) return;
          event.preventDefault();
        }}
        {...(mayMove ? handlers : {})}
      >
        {shown?.image && (
          <img
            src={sourceOf(shown)}
            alt=""
            draggable={false}
            decoding="sync"
            style={{
              left: ((placed.width - shown.width) / 2) * zoom,
              top: ((placed.height - shown.height) / 2) * zoom,
              width: shown.width * zoom,
              height: shown.height * zoom,
              ...(!isLocator && lying(shown, frame, zoom)),
            }}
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
            opacity: steering.isMoving ? 0.3 : undefined, // it fits again in a moment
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

const sourceOf = ({ image }: FramePicture) => `data:image/webp;base64,${image}`;

/** Lays the last picture where its places are now. */
function lying(shown: FramePicture, { centre, scale }: MapFrame, zoom: number) {
  const isThere =
    shown.scale === scale && shown.centre[0] === centre[0] && shown.centre[1] === centre[1];
  if (isThere) return undefined;
  const lie = lieOf(shown, { centre, scale });
  if (!lie) return { opacity: 0.35 }; // somewhere else altogether
  const [x, y] = [lie.middle[0] * lie.larger[0] * zoom, lie.middle[1] * lie.larger[1] * zoom];
  return { transform: `translate(${-x}px, ${-y}px) scale(${lie.larger[0]}, ${lie.larger[1]})` };
}
