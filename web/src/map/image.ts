import type { ImageView, Look, Statistics } from "../api/client";

/** How a raster is shown on the map. The address of its tiles holds all of it. */
export interface Style {
  look: string;
  bands: number[];
  index: boolean;
  ramp: Look["ramp"];
  mode: Look["mode"];
  /** One for each channel. Empty until the statistics are there. */
  ranges: [number, number][];
}

export type Stretch = "each" | "same" | "full";

/** The range of values of each channel that becomes black to white. */
export function rangesOf(
  { channels }: Statistics,
  stretch: Stretch,
  usual?: [number, number] | null,
): [number, number][] {
  if (usual && channels.length === 1) return [usual];
  if (stretch === "full") return channels.map((c) => [c.min, c.max]);
  if (stretch === "same") {
    const low = Math.min(...channels.map((c) => c.low));
    const high = Math.max(...channels.map((c) => c.high));
    return channels.map(() => [low, high]);
  }
  return channels.map((c) => [c.low, c.high]);
}

export function styleOf(look: Look): Style {
  const { id, bands, index, ramp, mode } = look;
  return { look: id, bands, index, ramp, mode, ranges: [] };
}

/** null while something is missing that the server would ask for. */
export function tilesOf(uid: string, style: Style, version: string): string | null {
  const channels = style.mode === "classes" ? 0 : style.index ? 1 : style.bands.length;
  if (style.ranges.length !== channels) return null;
  const parts = new URLSearchParams({
    bands: style.bands.join(","),
    index: String(style.index),
    ramp: style.ramp,
    mode: style.mode,
    ranges: style.ranges.map(([low, high]) => `${short(low)}:${short(high)}`).join(","),
    v: version,
  });
  return `${window.location.origin}/api/datasets/${uid}/tiles/{z}/{x}/{y}?${parts}`;
}

const short = (value: number) => String(Number(value.toPrecision(6)));

/** Four digits that matter: 0.0312, 1,540, 2.1e-7. */
export function shortNumber(value: number): string {
  const size = Math.abs(value);
  if (size !== 0 && (size < 1e-4 || size >= 1e7)) return value.toExponential(2);
  return Number(value.toPrecision(4)).toLocaleString("en-GB", { maximumSignificantDigits: 4 });
}

/** The same way of looking at another raster, if it has the bands for it. */
export function alike(style: Style, own: ImageView, other: ImageView): Style | null {
  if (style.look !== "custom" && style.look !== "single") {
    const look = other.looks.find(({ id }) => id === style.look);
    return look ? { ...styleOf(look), ramp: style.ramp } : null;
  }
  const nameOf = (view: ImageView, band: number) => {
    const found = view.bands.find(({ number }) => number === band);
    return found?.meaning || found?.name || String(band);
  };
  const bands = style.bands.map(
    (band) => other.bands.find(({ number }) => nameOf(other, number) === nameOf(own, band))?.number,
  );
  return bands.every((band) => band !== undefined)
    ? { ...style, bands: bands as number[], ranges: [] }
    : null;
}
