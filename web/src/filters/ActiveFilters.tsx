import { BookmarkPlus, X } from "lucide-react";
import { useState } from "react";
import { day } from "../format";
import { en } from "../i18n/en";
import { areaLabel } from "../map/areaLabel";
import { useAccess } from "../network/access";
import { useSaveSearch } from "../organise/queries";
import { NameDialog } from "../organise/SavedSearches";
import { type Facet, hasDates, isFiltered, rangeOf, useAppState } from "../state/state";
import { isDay } from "../ui/dates";
import { labelOf } from "./labels";

const t = en.filters;

/** Everything that narrows the results, each with a way to take it back. */
export function ActiveFilters() {
  const [state, dispatch] = useAppState();
  const { may_change } = useAccess();
  const [saving, setSaving] = useState(false);
  const save = useSaveSearch();
  if (!isFiltered(state)) return null;
  const chips: { key: string; text: string; remove: () => void }[] = [];
  if (state.text.trim()) {
    const remove = () => dispatch({ do: "text", text: "" });
    chips.push({ key: "text", text: `“${state.text.trim()}”`, remove });
  }
  if (state.area) {
    const remove = () =>
      dispatch(state.follow ? { do: "follow", on: false } : { do: "area", area: null });
    chips.push({ key: "area", text: areaLabel(state), remove });
  }
  for (const [facet, values] of Object.entries(state.choices) as [Facet, string[]][]) {
    for (const value of values) {
      chips.push({
        key: `${facet}-${value}`,
        text: labelOf(facet, value),
        remove: () => dispatch({ do: "toggle", facet, value }),
      });
    }
  }
  if (hasDates(state)) {
    const [from, to] = rangeOf(state).map((end) => (end && isDay(end) ? day(end) : end));
    const range = t.range(from ?? null, to ?? null);
    const remove = () => dispatch({ do: "years", years: [null, null] });
    chips.push({ key: "dates", text: state.fileDates ? t.changed(range) : range, remove });
  }
  return (
    <ul className="active-filters" aria-label={t.active}>
      {chips.map((chip) => (
        <li key={chip.key}>
          <span>{chip.text}</span>
          <button
            type="button"
            className="icon-button"
            aria-label={t.remove(chip.text)}
            onClick={chip.remove}
          >
            <X size={12} />
          </button>
        </li>
      ))}
      {chips.length > 1 && (
        <li className="clear">
          <button type="button" className="text-button" onClick={() => dispatch({ do: "clear" })}>
            {t.clearAll}
          </button>
        </li>
      )}
      {may_change && (
        <li className="clear">
          <button type="button" className="text-button" onClick={() => setSaving(true)}>
            <BookmarkPlus size={13} /> {en.searches.save}
          </button>
        </li>
      )}
      {saving && (
        <NameDialog
          title={en.searches.save}
          hint={en.searches.saveHint}
          name={chips.map((chip) => chip.text).join(", ")}
          onSave={(name) => save.mutate({ name })}
          onClose={() => setSaving(false)}
        />
      )}
    </ul>
  );
}
