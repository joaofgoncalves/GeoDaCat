/** Lets other panels move the map without knowing it. */
export type Bounds = number[];

let move: ((bounds: Bounds) => void) | null = null;

export function setCamera(next: typeof move) {
  move = next;
}

let shown: Bounds | null = null;

/** What the map shows at the moment: west, south, east, north. null without a map. */
export const mapView = () => shown;
export const setMapView = (bounds: Bounds | null) => {
  shown = bounds;
};

export function showOnMap(bounds: Bounds) {
  move?.(bounds);
}
