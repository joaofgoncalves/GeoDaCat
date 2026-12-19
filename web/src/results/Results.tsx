import { LayoutGrid, Map as MapIcon, Rows3 } from "lucide-react";
import { useCallback, useState } from "react";
import { isBusy, useResults, useSources } from "../api/queries";
import { en } from "../i18n/en";
import { type SortKey, useAppState } from "../state/state";
import { Gallery } from "./Gallery";
import { Table } from "./Table";

const t = en.results;
const SORTS: SortKey[] = ["name", "kind", "format", "crs", "folder", "size", "modified"];

export function Results() {
  const [state, dispatch] = useAppState();
  const [range, setRange] = useState({ first: 0, last: 60 });
  const results = useResults(range.first, range.last);
  const sources = useSources().data ?? [];
  const place = state.place;
  const here = place ? sources.filter((s) => s.id === place.source) : sources;
  const filtered = place?.folder != null || state.kinds.length > 0 || state.text.trim() !== "";
  const onRange = useCallback((first: number, last: number) => {
    setRange((old) => (old.first === first && old.last === last ? old : { first, last }));
  }, []);

  const shared = { total: results.total, row: results.row, onRange };
  return (
    <section className="results" aria-label={t.count(results.total)}>
      <header className="results-head">
        <p className="trail">{place ? place.trail.join(" / ") : en.sources.all}</p>
        <p className="quiet" aria-live="polite">
          {results.loaded && t.count(results.total)}
        </p>
        <span className="spacer" />
        {state.view === "gallery" && (
          <label className="sort">
            {t.sort}
            <select
              value={state.sort}
              onChange={(e) => dispatch({ do: "sort", by: e.target.value as SortKey })}
            >
              {SORTS.map((key) => (
                <option key={key} value={key}>
                  {t.columns[key]}
                </option>
              ))}
            </select>
          </label>
        )}
        <button
          type="button"
          className="toggle map-toggle"
          aria-pressed={state.map}
          onClick={() => dispatch({ do: "toggleMap" })}
        >
          <MapIcon size={15} /> {t.map}
        </button>
        <span className="segments">
          <button
            type="button"
            className="toggle"
            aria-pressed={state.view === "table"}
            onClick={() => dispatch({ do: "view", view: "table" })}
          >
            <Rows3 size={15} /> {t.table}
          </button>
          <button
            type="button"
            className="toggle"
            aria-pressed={state.view === "gallery"}
            onClick={() => dispatch({ do: "view", view: "gallery" })}
          >
            <LayoutGrid size={15} /> {t.gallery}
          </button>
        </span>
      </header>
      {results.error ? (
        <p className="bad pad" role="alert">
          {results.error.message}
        </p>
      ) : results.loaded && results.total === 0 ? (
        <div className="nothing">
          <p>{filtered ? t.none : here.some(isBusy) ? t.noneYet : t.noneHere}</p>
          {filtered && (
            <button type="button" onClick={() => dispatch({ do: "clearFilters" })}>
              {t.clear}
            </button>
          )}
        </div>
      ) : state.view === "table" ? (
        <Table {...shared} />
      ) : (
        <Gallery {...shared} />
      )}
    </section>
  );
}
