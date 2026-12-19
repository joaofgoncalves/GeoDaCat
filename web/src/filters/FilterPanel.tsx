import { ChevronDown } from "lucide-react";
import { useId, useState } from "react";
import type { Facets } from "../api/client";
import { useResults } from "../api/queries";
import { en, number } from "../i18n/en";
import { type Facet, isFiltered, useAppState } from "../state/state";
import { labelOf } from "./labels";
import { Years } from "./Years";

const t = en.filters;
const ORDER: Facet[] = ["theme", "format", "geometry", "resolution", "crs", "position", "state"];
const FEW = 6;

export function FilterPanel() {
  const { facets } = useResults(0, 0);
  if (!facets) return null;
  return (
    <section className="filters" aria-labelledby="filters-title">
      <h2 id="filters-title">{t.title}</h2>
      <Section facet="theme" facets={facets} />
      <Years counts={facets.year ?? []} />
      {ORDER.slice(1).map((facet) => (
        <Section key={facet} facet={facet} facets={facets} />
      ))}
    </section>
  );
}

function Section({ facet, facets }: { facet: Facet; facets: Facets }) {
  const [state, dispatch] = useAppState();
  const [all, setAll] = useState(false);
  const id = useId();
  const chosen = state.choices[facet] ?? [];
  const found = facets[facet] ?? [];
  const missing = chosen.filter((value) => !found.some((entry) => entry.value === value));
  const entries = [...found, ...missing.map((value) => ({ value, count: 0 }))];
  // A filter with a single value changes nothing. Once something is chosen, all of them stay,
  // or the panel would jump with every click.
  if (entries.length === 0 || (entries.length < 2 && !isFiltered(state))) return null;
  const isLong = entries.length > FEW + 2; // a button for one or two more would be silly
  const shown =
    all || !isLong ? entries : entries.filter((e, i) => i < FEW || chosen.includes(e.value));
  const largest = Math.max(1, ...entries.map((entry) => entry.count));
  return (
    <details className="facet" open={!t.closed.includes(facet) || chosen.length > 0}>
      <summary>
        <span>{t.names[facet]}</span>
        {chosen.length > 0 && <span className="badge">{chosen.length}</span>}
        <ChevronDown size={14} />
      </summary>
      <ul>
        {shown.map(({ value, count }) => (
          <li key={value}>
            <label htmlFor={`${id}-${value}`} className={count === 0 ? "faded" : undefined}>
              <input
                id={`${id}-${value}`}
                type="checkbox"
                checked={chosen.includes(value)}
                onChange={() => dispatch({ do: "toggle", facet, value })}
              />
              <span className={value === "" ? "name quiet" : "name"}>{labelOf(facet, value)}</span>
              <span className="bar" style={{ inlineSize: `${(count / largest) * 36}px` }} />
              <span className="count">{number(count)}</span>
            </label>
          </li>
        ))}
      </ul>
      {isLong && (
        <button type="button" className="text-button" onClick={() => setAll(!all)}>
          {all ? t.fewer : t.all(entries.length)}
        </button>
      )}
    </details>
  );
}
