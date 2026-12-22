export interface Colour {
  r: number;
  g: number;
  b: number;
  a: number;
}

/** Reads what a browser answers for a colour: rgb(27, 37, 48) or rgba(27, 37, 48, 0.35). */
export function read(text: string): Colour | null {
  const found = text
    .match(/^rgba?\(([^)]+)\)$/)?.[1]
    ?.split(/[\s,/]+/)
    .map(Number);
  if (!found || found.length < 3 || found.some(Number.isNaN)) return null;
  const [r = 0, g = 0, b = 0, a = 1] = found;
  return { r, g, b, a };
}

/** What one sees when a colour lies on another. */
export function over(top: Colour, below: Colour): Colour {
  const mix = (one: "r" | "g" | "b") => top[one] * top.a + below[one] * (1 - top.a);
  return { r: mix("r"), g: mix("g"), b: mix("b"), a: 1 };
}

export function hex({ r, g, b }: Colour): string {
  const two = (value: number) => Math.round(value).toString(16).padStart(2, "0");
  return `#${two(r)}${two(g)}${two(b)}`;
}
