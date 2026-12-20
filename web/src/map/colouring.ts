import type { ExpressionSpecification } from "maplibre-gl";
import type { components } from "../api/schema";
import { en } from "../i18n/en";
import { show } from "../table/show";

/** Which colour a feature gets by the value of one field. */

export const LAYER = "vector-layer";
export const LAYER_PARTS = ["layer-fill", "layer-line", "layer-point"];

type Summary = components["schemas"]["ColumnSummary"];

export interface Colouring {
  expression: ExpressionSpecification | string;
  classes: { label: string; colour: string; count: number | null }[];
  ramp: { low: number; high: number; stops: string[] } | null;
}

const PLAIN = { light: "#2f66cf", dark: "#7ba6f5" };
const OTHER = { light: "#8a96a1", dark: "#77848f" };
// Seven colours and one for the rest. More could not be told apart.
const CLASSES = {
  light: ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2"],
  dark: ["#338ced", "#e76624", "#00a888", "#d28e05", "#e24d8b", "#0aac23", "#9887ef"],
};
// From little to much, in one colour. The end for little lies near the background.
const RAMP = {
  light: ["#b6d5f8", "#6aabf1", "#257de0", "#1757ac", "#0e3d7e"],
  dark: ["#0f4a96", "#1b64be", "#338ced", "#84b9f3", "#cce3fd"],
};

/** Numbers with many values get a scale, everything else a colour for each frequent value. */
export function colouring(
  summary: Summary | undefined,
  kind: string | undefined,
  isDark: boolean,
): Colouring {
  const look = isDark ? "dark" : "light";
  const none = { expression: PLAIN[look], classes: [], ramp: null };
  if (!summary) return none;
  const { low, high, distinct, top } = summary;
  const isScale =
    kind === "number" &&
    typeof low === "number" &&
    typeof high === "number" &&
    low < high &&
    (distinct === null || distinct > CLASSES.light.length);
  if (isScale) {
    const stops = RAMP[look];
    const steps = stops.flatMap((colour, i) => [
      low + ((high - low) * i) / (stops.length - 1),
      colour,
    ]);
    const scale = ["interpolate", ["linear"], ["get", "v"], ...steps];
    const expression = ["case", ["==", ["typeof", ["get", "v"]], "number"], scale, OTHER[look]];
    return {
      expression: expression as unknown as ExpressionSpecification,
      classes: [],
      ramp: { low, high, stops },
    };
  }
  const shown = top.slice(0, CLASSES.light.length).filter(({ value }) => value !== null);
  if (shown.length === 0) return none;
  const colours = CLASSES[look];
  const pairs = shown.flatMap(({ value }, i) => [String(value), colours[i] ?? OTHER[look]]);
  const expression = ["match", ["to-string", ["get", "v"]], ...pairs, OTHER[look]];
  const classes = shown.map(({ value, count }, i) => ({
    label: show(value),
    colour: colours[i] ?? OTHER[look],
    count: count as number | null,
  }));
  const rest = summary.rows - shown.reduce((sum, { count }) => sum + count, 0);
  if (rest > 0) classes.push({ label: en.vectorLayer.other, colour: OTHER[look], count: rest });
  return { expression: expression as unknown as ExpressionSpecification, classes, ramp: null };
}
