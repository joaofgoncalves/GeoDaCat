import { ChartColumn, LayoutGrid, Rows3, Rows4 } from "lucide-react";
import { useCallback, useState } from "react";
import { api, type Item, type SortKey, unwrap } from "../api/client";
import { isBusy, useResults, useSources } from "../api/queries";
import { MapButtons } from "../composer/MapButtons";
import { ExportDialog } from "../export/ExportDialog";
import { ExportMenu } from "../export/ExportMenu";
import { ActiveFilters } from "../filters/ActiveFilters";
import { en } from "../i18n/en";
import { useAccess } from "../network/access";
import { useProjects } from "../organise/queries";
import { SelectionBar } from "../organise/SelectionBar";
import { PaneButtons } from "../shell/PaneButtons";
import {
  canRank,
  isFiltered,
  markedCount,
  queryOf,
  rememberPictures,
  selectionOf,
  sortOf,
  useAppState,
} from "../state/state";
import { Gallery } from "./Gallery";
import { Overview } from "./Overview";
import { compactRows, Table } from "./Table";

const t = en.results;
const VIEWS = [
  { view: "table", isCompact: false, label: t.table, icon: Rows3 },
  { view: "table", isCompact: true, label: t.compact, icon: Rows4 },
  { view: "gallery", isCompact: false, label: t.gallery, icon: LayoutGrid },
  { view: "overview", isCompact: false, label: t.overview, icon: ChartColumn },
] as const;
const SORTS: SortKey[] = [
  "name",
  "kind",
  "format",
  "crs",
  "folder",
  "size",
  "modified",
  "year",
  "acquired",
  "cloud",
];

export function Results({ isClosed }: { isClosed: boolean }) {
  const [state, dispatch] = useAppState();
  const { may_change } = useAccess();
  const compact = compactRows.use();
  const [range, setRange] = useState({ first: 0, last: 60 });
  const results = useResults(range.first, range.last);
  const sources = useSources().data ?? [];
  const place = state.place;
  const here = place?.source ? sources.filter((s) => s.id === place.source) : sources;
  const filtered = place?.folder != null || place?.project != null || isFiltered(state);
  const ranked = canRank(state);
  const onRange = useCallback((first: number, last: number) => {
    setRange((old) => (old.first === first && old.last === last ? old : { first, last }));
  }, []);

  const [exporting, setExporting] = useState<"all" | "marked" | null>(null);
  const picked = markedCount(state, results.total);
  const wanted = async () => {
    const order = { sort: sortOf(state), descending: state.descending };
    const among = exporting === "marked" ? selectionOf(state) : null;
    const found: Item[] = [];
    // Those without a picture do not count, so the first page may not be enough.
    const limit = en.export.most;
    for (let offset = 0; found.length < limit; offset += limit) {
      const body = { query: queryOf(state), ...order, among, offset, limit };
      const { items } = await unwrap(api.POST("/api/search", { body }));
      found.push(...items.filter((item) => item.preview === "ready"));
      if (items.length < limit) break;
    }
    return found.slice(0, limit);
  };

  const example = [0, 1, 2, 3, 4].map(results.row).find((item) => item?.preview === "ready");
  const shared = { total: results.total, row: results.row, onRange };
  return (
    <section
      className={isClosed ? "results closed" : "results"}
      aria-label={t.count(results.total)}
    >
      <header className="results-head">
        <p className="trail">{place ? place.trail.join(" / ") : en.sources.all}</p>
        <p className="quiet" aria-live="polite">
          {results.loaded && t.count(results.total)}
        </p>
        {place?.project && <MapsOfProject id={place.project} />}
        <Pictures hidden={results.hiddenPictures} />
        <span className="spacer" />
        {results.total > 0 && (
          <ExportMenu
            className="icon-button"
            label={en.exportMenu.all}
            what={() => ({ query: queryOf(state) })}
            count={results.total}
            onPictures={() => setExporting("all")}
          />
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
        <fieldset className="segments">
          <legend className="hidden">{t.show}</legend>
          {VIEWS.map(({ view, isCompact, label, icon: Icon }) => (
            <button
              key={label}
              type="button"
              className="toggle"
              aria-label={label}
              title={label}
              aria-pressed={state.view === view && (view !== "table" || compact === isCompact)}
              onClick={() => {
                if (view === "table") compactRows.set(isCompact);
                dispatch({ do: "view", view });
              }}
            >
              <Icon size={15} /> <span className="label">{label}</span>
            </button>
          ))}
        </fieldset>
        {!state.table && <PaneButtons pane="list" />}
      </header>
      {exporting && (
        <ExportDialog
          subject={wanted}
          example={example}
          count={Math.min(exporting === "marked" ? picked : results.total, en.export.most)}
          onClose={() => setExporting(null)}
        />
      )}
      <ActiveFilters />
      {results.error ? (
        <p className="bad pad" role="alert">
          {results.error.message}
        </p>
      ) : results.loaded && results.total === 0 ? (
        <div className="nothing">
          <p>
            {place?.project && !isFiltered(state)
              ? en.projects.emptyOne
              : filtered
                ? t.none
                : here.some(isBusy)
                  ? t.noneYet
                  : t.noneHere}
          </p>
          {filtered && (
            <button type="button" onClick={() => dispatch({ do: "clear" })}>
              {t.clear}
            </button>
          )}
        </div>
      ) : state.view === "overview" ? (
        <Overview />
      ) : state.view === "table" ? (
        <Table {...shared} />
      ) : (
        <Gallery {...shared} />
      )}
      <SelectionBar total={results.total}>
        {may_change && <MapButtons what={selectionOf(state)} />}
        <ExportMenu
          className="plain"
          label={en.selection.export}
          withText
          what={() => selectionOf(state)}
          count={picked}
          onPictures={() => setExporting("marked")}
        />
      </SelectionBar>
    </section>
  );
}

/** The way from the data of a project to its maps. */
function MapsOfProject({ id }: { id: number }) {
  const [, dispatch] = useAppState();
  const maps = useProjects().data?.find((one) => one.id === id)?.maps;
  if (!maps) return null;
  return (
    <button
      type="button"
      className="text-button"
      title={en.maps.ofProject}
      onClick={() => dispatch({ do: "workspace", workspace: "maps", mapsIn: id })}
    >
      {en.maps.count(maps)}
    </button>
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
