import { type PointerEvent as ReactPointerEvent, useRef } from "react";
import { en } from "../../i18n/en";
import type { MapFrame } from "../document";
import type { FramePicture } from "../queries";
import type { Box } from "./FrameView";
import { above, areaOn, type Point, under, type View } from "./ground";
import type { Steering } from "./steering";

const t = en.composer;
const HANDLE = 9; // pixels

interface Props {
  steering: Steering;
  /** The map that lies around, and the part of it that the inset shows enlarged. */
  parent: MapFrame;
  detail: MapFrame;
  box: Box;
  drawn: { parent: FramePicture; detail: FramePicture };
  zoom: number;
  isChosen: boolean;
  onChoose: (event: { shiftKey: boolean }) => void;
}

/**
 * The area of an inset on its map, to take in the hand: pulled at its edge it goes elsewhere, and
 * at its corners it gets larger. The line that is printed is part of the picture below. The keys
 * do the same in the inset itself, so this is for the mouse only.
 */
export function DetailArea(props: Props) {
  const { steering, parent, detail, box, drawn, zoom, isChosen, onChoose } = props;
  const { viewOf, show, done, drop } = steering;
  const svg = useRef<SVGSVGElement>(null);
  const start = useRef<{ at: Point; middle: Point; view: View; isSize: boolean } | null>(null);

  const at = above(drawn.parent, parent, detail.centre);
  if (!at) return null; // far outside
  const corners = areaOn(drawn.parent, parent, drawn.detail, detail).map(
    ([x, y]): Point => [(at[0] + x + box.width / 2) * zoom, (at[1] + y + box.height / 2) * zoom],
  );

  const pointOf = (event: { clientX: number; clientY: number }): Point => {
    const { left = 0, top = 0 } = svg.current?.getBoundingClientRect() ?? {};
    return [
      (event.clientX - left) / zoom - box.width / 2,
      (event.clientY - top) / zoom - box.height / 2,
    ];
  };
  const handlers = (isSize: boolean) => ({
    onPointerDown: (event: ReactPointerEvent<SVGElement>) => {
      const view = viewOf(detail.id);
      done();
      const middle = view && above(drawn.parent, parent, view.centre);
      if (event.button !== 0 || !view || !middle) return;
      event.currentTarget.setPointerCapture(event.pointerId);
      start.current = { at: pointOf(event), middle, view, isSize };
      onChoose(event);
    },
    onPointerMove: (event: ReactPointerEvent<SVGElement>) => {
      if (!start.current) return;
      const { at, middle, view } = start.current;
      const [x, y] = pointOf(event);
      if (start.current.isSize) {
        const before = Math.hypot(at[0] - middle[0], at[1] - middle[1]);
        const after = Math.hypot(x - middle[0], y - middle[1]);
        const scale = Math.max(50, view.scale * Math.max(0.02, after / Math.max(0.1, before)));
        show(detail.id, { ...view, scale }, true);
        return;
      }
      const to: Point = [middle[0] + x - at[0], middle[1] + y - at[1]];
      const centre = under(drawn.parent, parent, to);
      if (centre) show(detail.id, { ...view, centre }, true);
    },
    onPointerCancel: () => {
      start.current = null;
      drop();
    },
    onPointerUp: () => {
      if (start.current) done();
      start.current = null;
    },
  });
  const outline = corners.map((one) => one.join()).join(" ");
  return (
    <svg
      ref={svg}
      className={isChosen ? "detail-area chosen" : "detail-area"}
      aria-hidden="true"
      style={{
        left: box.x * zoom,
        top: box.y * zoom,
        width: box.width * zoom,
        height: box.height * zoom,
      }}
    >
      <polygon className="line" points={outline} />
      {!detail.lock_centre && (
        <polygon className="grip" points={outline} {...handlers(false)}>
          <title>{t.moveArea}</title>
        </polygon>
      )}
      {isChosen &&
        !detail.lock_scale &&
        corners.map(([x, y], i) => (
          <rect
            key={i}
            className={i % 2 ? "corner rising" : "corner"}
            x={x - HANDLE / 2}
            y={y - HANDLE / 2}
            width={HANDLE}
            height={HANDLE}
            {...handlers(true)}
          >
            <title>{t.sizeArea}</title>
          </rect>
        ))}
    </svg>
  );
}
