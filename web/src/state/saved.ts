import type { SavedSearch } from "../api/client";
import { type Facet, narrower, nothing, type Search } from "./state";

/** A saved search as the interface holds it. null when the place it looks in is gone. */
export function searchOf({ query, view, trail }: SavedSearch): Search | null {
  if (!query) return null;
  const { source = null, folder = null, project = null } = query;
  const { year_from = null, year_to = null, ...others } = query.choices ?? {};
  const {
    day_from = null,
    day_to = null,
    day_touches = false,
    date_of = "data",
    ...values
  } = others;
  const choices: Search["choices"] = {};
  for (const [facet, chosen] of Object.entries(values)) {
    if (chosen.length > 0) choices[facet as Facet] = chosen;
  }
  return {
    ...nothing,
    place: source || project ? { source, folder, project, trail } : null,
    text: query.text ?? "",
    area: query.area ?? null,
    areaName: view.area_name ?? null,
    relation: query.relation ?? "intersects",
    follow: view.follow ?? false,
    choices,
    ...narrower([year_from, year_to], [day_from, day_to]),
    fileDates: date_of === "file",
    rough: day_touches,
    sort: view.sort ?? null,
    descending: view.descending ?? false,
  };
}
