import { en } from "../i18n/en";
import type { Facet } from "../state/state";

const named: Partial<Record<Facet, Record<string, string>>> = {
  kind: en.kinds,
  position: en.filters.positions,
  state: en.filters.states,
  hint: en.filters.hints,
};

/** What a value of a filter is called in the interface. */
export function labelOf(facet: Facet, value: string): string {
  if (value === "") return en.filters.unknown[facet] ?? en.filters.notStated;
  return named[facet]?.[value] ?? value;
}
