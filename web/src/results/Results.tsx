import { ImageDown, LayoutGrid, Map as MapIcon, Rows3 } from "lucide-react";
import { useCallback, useState } from "react";
import { api, type SortKey, unwrap } from "../api/client";
import { isBusy, useResults, useSources } from "../api/queries";
import { ExportDialog } from "../export/ExportDialog";
import { ActiveFilters } from "../filters/ActiveFilters";
import { en } from "../i18n/en";
import {
  canRank,
  isFiltered,
  queryOf,
  rememberPictures,
  sortOf,
  useAppState,
} from "../state/state";
import { Gallery } from "./Gallery";
import { Table } from "./Table";

const t = en.results;
const SORTS: SortKey[] = ["name", "kind", "format", "crs", "folder", "size", "modified", "year"];

export function Results() {
  const [state, dispatch] = useAppState();
  const [range, setRange] = useState({ first: 0, last: 60 });
  const results = useResults(range.first, range.last);
  const sources = useSources().data ?? [];
  const place = state.place;
  const here = place ? sources.filter((s) => s.id === place.source) : sources;
  const filtered = place?.folder != null || isFiltered(state);
  const ranked = canRank(state);
  const onRange = useCallback((first: number, last: number) => {
    setRange((old) => (old.first === first && old.last === last ? old : { first, last }));
  }, []);

  const [exporting, setExporting] = useState(false);
  const allResults = async () => {
    const body = { query: queryOf(state), sort: sortOf(state), descending: state.descending };
    const page = await unwrap(
      api.POST("/api/search", { body: { ...body, limit: en.export.most } }),
    );
    return page.items.filter((item) => item.preview === "ready");
  };

  const example = [0, 1, 2, 3, 4].map(results.row).find((item) => item?.preview === "ready");
  const shared = { total: results.total, row: results.row, onRange };
  return (
    <section className="results" aria-label={t.count(results.total)}>
      <header className="results-head">
        <p className="trail">{place ? place.trail.join(" / ") : en.sources.all}</p>
        <p className="quiet" aria-live="polite">
          {results.loaded && t.count(results.total)}
        </p>
        <Pictures hidden={results.hiddenPictures} />
        <span className="spacer" />
        {results.total > 0 && (
          <button
            type="button"
            className="icon-button"
            title={en.export.all}
            aria-label={en.export.all}
            onClick={() => setExporting(true)}
          >
            <ImageDown size={16} />
          </button>
        )}
        {(state.view === "gallery" || ranked) && (
          <label className="sort">
            {t.sort}
            <select
              value={sortOf(state)}
              onChange={(e) => dispatch({ do: "sort", by: e.target.value as SortKey })}
            >
              {ranked && <option value="best">{t.best}</option>}
              {SORTS.map((key) => (
                <option key={key} value={key}>
                  {t.columns[key as keyof typeof t.columns]}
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
      {exporting && (
        <ExportDialog
          subject={allResults}
          example={example}
          count={Math.min(results.total, en.export.most)}
          onClose={() => setExporting(false)}
        />
      )}
      <ActiveFilters />
      {results.error ? (
        <p className="bad pad" role="alert">
          {results.error.message}
        </p>
      ) : results.loaded && results.total === 0 ? (
        <div className="nothing">
          <p>{filtered ? t.none : here.some(isBusy) ? t.noneYet : t.noneHere}</p>
          {filtered && (
            <button type="button" onClick={() => dispatch({ do: "clear" })}>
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

/** Plots and scans are rasters too, but rarely what somebody looks for in a map catalogue. */
function Pictures({ hidden }: { hidden: number }) {
  const [state, dispatch] = useAppState();
  if (hidden === 0 && !state.pictures) return null;
  const show = (on: boolean) => {
    rememberPictures(on);
    dispatch({ do: "pictures", show: on });
  };
  return (
    <p className="pictures quiet" title={t.pictures.hint}>
      {!state.pictures && t.pictures.hidden(hidden)}{" "}
      <button type="button" className="text-button" onClick={() => show(!state.pictures)}>
        {state.pictures ? t.pictures.hide : t.pictures.show}
      </button>
    </p>
  );
}
