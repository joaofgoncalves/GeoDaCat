import { length } from "../format";
import { en } from "../i18n/en";
import type { Search } from "../state/state";

const t = en.map.labels;

/** The search area in a few words. */
export function areaLabel({ area, areaName, follow }: Search): string {
  if (follow || !area) return t.view;
  if (area.type === "circle") return t.around(areaName ?? t.point, length(area.radius));
  if (area.type === "dataset") return t.dataset(areaName ?? t.anotherDataset);
  if (area.type === "polygon" && areaName) return areaName;
  return t[area.type];
}
