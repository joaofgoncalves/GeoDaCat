/** Lets other panels move the map without knowing it. */
export type Bounds = number[];

let move: ((bounds: Bounds) => void) | null = null;

export function setCamera(next: typeof move) {
  move = next;
}

export function showOnMap(bounds: Bounds) {
  move?.(bounds);
}
