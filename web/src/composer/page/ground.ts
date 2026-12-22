import type { FramePicture } from "../queries";

/**
 * Where places lie on a map that has been drawn, and what the map shows after it was moved.
 *
 * The server sends a net of places with each picture. Between them, straight lines are exact
 * enough, in every projection. Positions are millimetres from the middle of the picture, to the
 * right and down.
 */
export type Drawn = Pick<FramePicture, "centre" | "scale" | "width" | "height" | "places">;
export type Point = [number, number];
/** What a map shows: the place in its middle, and its scale. */
export interface View {
  centre: Point;
  scale: number;
}

type Place = [longitude: number, latitude: number, wider: number, higher: number];

/** The difference of two longitudes, the short way round. */
const turnsOff = (degrees: number) => degrees - 360 * Math.round(degrees / 360);

/** The place at a position, or null where the net or the Earth ends. */
export function placeAt({ places, width, height }: Drawn, [x, y]: Point): Place | null {
  const side = Math.round(Math.sqrt(places.length));
  const right = ((x / width + 1) / 2) * (side - 1);
  const down = ((y / height + 1) / 2) * (side - 1);
  if (!(right >= 0 && down >= 0 && right <= side - 1 && down <= side - 1)) return null;
  const column = Math.min(Math.floor(right), side - 2);
  const row = Math.min(Math.floor(down), side - 2);
  const corners = [0, 1, side, side + 1].map((more) => places[row * side + column + more]);
  const first = corners[0];
  if (!first || corners.some((one) => !one)) return null;
  const [u, v] = [right - column, down - row];
  const shares = [(1 - u) * (1 - v), u * (1 - v), (1 - u) * v, u * v];
  const found: Place = [0, 0, 0, 0];
  corners.forEach((corner, i) => {
    const share = shares[i] ?? 0;
    corner?.forEach((value, k) => {
      const near = k === 0 ? first[0] + turnsOff(value - first[0]) : value;
      found[k] = (found[k] ?? 0) + share * near;
    });
  });
  found[0] = turnsOff(found[0]);
  return found;
}

/** Where a place lies on the picture, found by going towards it. Null when it is too far away. */
export function positionOf(drawn: Drawn, [longitude, latitude]: Point): Point | null {
  const step = drawn.width / 200;
  const off = (at: Place): Point => [turnsOff(longitude - at[0]), latitude - at[1]];
  let [x, y] = [0, 0];
  for (let i = 0; i < 12; i++) {
    const here = placeAt(drawn, [x, y]);
    if (!here) return null;
    const right = placeAt(drawn, [x + step, y]) ?? placeAt(drawn, [x - step, y]);
    const down = placeAt(drawn, [x, y + step]) ?? placeAt(drawn, [x, y - step]);
    if (!right || !down) return null;
    // At the last edge of the net the step went the other way.
    const across = x + step > drawn.width ? -step : step;
    const along = y + step > drawn.height ? -step : step;
    const a = turnsOff(right[0] - here[0]) / across;
    const b = turnsOff(down[0] - here[0]) / along;
    const c = (right[1] - here[1]) / across;
    const d = (down[1] - here[1]) / along;
    const [east, north] = off(here);
    const size = a * d - b * c;
    if (!size) return null;
    const dx = (d * east - b * north) / size;
    const dy = (a * north - c * east) / size;
    x += dx;
    y += dy;
    if (Math.hypot(dx, dy) < 1e-4) return [x, y];
  }
  return null;
}

/** How a drawn picture has to lie to show another view. */
export interface Lie {
  /** Where the middle of the view lies on the picture. */
  middle: Point;
  /** How much larger the picture has to be, across and down. */
  larger: Point;
}

export function lieOf(drawn: Drawn, view: View): Lie | null {
  const middle = positionOf(drawn, view.centre);
  const place = middle && placeAt(drawn, middle);
  if (!middle || !place) return null;
  const larger = drawn.scale / view.scale;
  return { middle, larger: [larger / place[2], larger / place[3]] };
}

const onPicture = ({ middle, larger }: Lie, [x, y]: Point): Point => [
  middle[0] + x / larger[0],
  middle[1] + y / larger[1],
];

/** The place under a point of the map as it lies now. */
export function under(drawn: Drawn, view: View, point: Point): Point | null {
  const lie = lieOf(drawn, view);
  const place = lie && placeAt(drawn, onPicture(lie, point));
  return place ? [place[0], place[1]] : null;
}

/** Where a place lies on the map as it lies now. */
export function above(drawn: Drawn, view: View, place: Point): Point | null {
  const lie = lieOf(drawn, view);
  const at = lie && positionOf(drawn, place);
  if (!lie || !at) return null;
  return [(at[0] - lie.middle[0]) * lie.larger[0], (at[1] - lie.middle[1]) * lie.larger[1]];
}

/**
 * The view, in this scale, in which the place that is under `from` now lies under `to`.
 * Dragging moves it there, and zooming leaves it where the pointer is.
 */
export function held(
  drawn: Drawn,
  view: View,
  from: Point,
  to: Point = from,
  scale = view.scale,
): View | null {
  const lie = lieOf(drawn, view);
  if (!lie) return null;
  const fixed = onPicture(lie, from);
  const larger = drawn.scale / scale;
  let place = placeAt(drawn, lie.middle);
  // The stretch of the projection in the new middle depends on where that is.
  for (let i = 0; i < 4 && place; i++) {
    place = placeAt(drawn, [
      fixed[0] - (to[0] / larger) * place[2],
      fixed[1] - (to[1] / larger) * place[3],
    ]);
  }
  return place && { centre: [place[0], place[1]], scale };
}

/**
 * The corners of what one map shows, on another map: millimetres there from its middle. The last
 * picture of the first says how the area is turned and stretched, although it may have been drawn
 * far from where the map is by now.
 */
export function areaOn(
  around: Drawn,
  aroundView: View,
  drawn: Drawn,
  { scale, box }: { scale: number; box: { width: number; height: number } },
): Point[] {
  const [wide, high] = [box.width / 2, box.height / 2];
  const sides: Point[] = [
    [-wide, -high],
    [wide, -high],
    [wide, high],
    [-wide, high],
  ];
  const middle = above(around, aroundView, [drawn.centre[0], drawn.centre[1]]);
  const view: View = { centre: [drawn.centre[0], drawn.centre[1]], scale };
  const exact = sides.flatMap((side): Point[] => {
    const place = under(drawn, view, side);
    const at = place && above(around, aroundView, place);
    return at && middle ? [[at[0] - middle[0], at[1] - middle[1]]] : [];
  });
  if (exact.length === sides.length) return exact;
  const smaller = scale / aroundView.scale;
  return sides.map(([x, y]) => [x * smaller, y * smaller]);
}
