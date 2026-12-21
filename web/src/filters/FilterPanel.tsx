import { ChevronDown, ChevronsDownUp, ChevronsUpDown } from "lucide-react";
import { useId, useState } from "react";
import type { Facets } from "../api/client";
import { useResults } from "../api/queries";
import { en, number } from "../i18n/en";
import { useAccess } from "../network/access";
import { TagsDialog } from "../organise/TagsDialog";
import { ThemesDialog } from "../organise/ThemesDialog";
import { type Facet, isFiltered, useAppState } from "../state/state";
import { Fold, setFolds, useFolds } from "../ui/Fold";
import { Hint } from "../ui/Hint";
import { PanelSection } from "../ui/PanelSection";
import { labelOf } from "./labels";
import { Years } from "./Years";

const t = en.filters;
const ORDER: Facet[] = [
  "tag",
  "theme",
  "mission",
  "cloud",
  "level",
  "tile",
  "format",
  "geometry",
  "resolution",
  "crs",
  "position",
  "state",
  "hint",
];
const FEW = 6;

export function FilterPanel() {
  const { facets } = useResults(0, 0);
  if (!facets) return null;
  return (
    <PanelSection id="filters" title={t.title} className="filters" tools={<FoldAll />}>
      {ORDER.slice(0, 2).map((facet) => (
        <Section key={facet} facet={facet} facets={facets} />
      ))}
      <Years counts={facets.year ?? []} months={facets.month ?? []} />
      {ORDER.slice(2).map((facet) => (
        <Section key={facet} facet={facet} facets={facets} />
      ))}
    </PanelSection>
  );
}

const foldOf = (facet: Facet | "year") => `filter.${facet}`;
const isOpenAtFirst = (facet: Facet | "year") => !t.closed.includes(facet);
const FOLDS = [...ORDER, "year" as const];

/** Folds all filters to their names, so that every one is in sight, or opens them all. */
function FoldAll() {
  const folds = useFolds();
  const anyOpen = FOLDS.some((facet) => folds[foldOf(facet)] ?? isOpenAtFirst(facet));
  const label = anyOpen ? t.foldAll : t.unfoldAll;
  return (
    <button
      type="button"
      className="icon-button"
      aria-label={label}
      title={label}
      onClick={() => setFolds(Object.fromEntries(FOLDS.map((facet) => [foldOf(facet), !anyOpen])))}
    >
      {anyOpen ? <ChevronsDownUp size={14} /> : <ChevronsUpDown size={14} />}
    </button>
  );
}

function Section({ facet, facets }: { facet: Facet; facets: Facets }) {
  const [state, dispatch] = useAppState();
  const [all, setAll] = useState(false);
  const [managing, setManaging] = useState(false);
  const { may_change } = useAccess();
  const id = useId();
  const chosen = state.choices[facet] ?? [];
  const found = facets[facet] ?? [];
  const missing = chosen.filter((value) => !found.some((entry) => entry.value === value));
  const entries = [...found, ...missing.map((value) => ({ value, count: 0 }))];
  // A filter with a single value changes nothing. Once something is chosen, all of them stay,
  // or the panel would jump with every click.
  const isSingle = entries.length < 2 && !isFiltered(state) && facet !== "tag";
  if (entries.length === 0 || isSingle) return null;
  const isLong = entries.length > FEW + 2; // a button for one or two more would be silly
  const shown =
    all || !isLong ? entries : entries.filter((e, i) => i < FEW || chosen.includes(e.value));
  const largest = Math.max(1, ...entries.map((entry) => entry.count));
  return (
    <Fold
      id={foldOf(facet)}
      className="facet"
      open={isOpenAtFirst(facet) || chosen.length > 0}
      summary={
        <>
          <span>{t.names[facet]}</span>
          {chosen.length > 0 && <span className="badge">{chosen.length}</span>}
          <ChevronDown size={14} />
        </>
      }
    >
      {facet === "theme" && (
        <p className="facet-note quiet">
          {en.themes.guessed}
          <Hint label={en.themes.general}>
            <p>{en.themes.generalText}</p>
          </Hint>
        </p>
      )}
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
      {facet === "tag" && may_change && (
        <button type="button" className="text-button" onClick={() => setManaging(true)}>
          {en.tags.manage}…
        </button>
      )}
      {facet === "theme" && may_change && (
        <button type="button" className="text-button" onClick={() => setManaging(true)}>
          {en.themes.manage}…
        </button>
      )}
      {managing && facet === "tag" && <TagsDialog onClose={() => setManaging(false)} />}
      {managing && facet === "theme" && <ThemesDialog onClose={() => setManaging(false)} />}
    </Fold>
  );
}
