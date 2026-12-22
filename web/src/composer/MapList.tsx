import { Copy, Files, FolderInput, Plus, Search, SquareDashed, Trash2, X } from "lucide-react";
import { useState } from "react";
import { en, when } from "../i18n/en";
import { useAccess } from "../network/access";
import { ChooseProject } from "../organise/ChooseProject";
import { dragMaps, useDrop } from "../organise/drag";
import { ProjectTree } from "../organise/Projects";
import { NewProject } from "../organise/ProjectsPanel";
import { useMoveMaps, useProjects, useRemoveMaps } from "../organise/queries";
import { useAppState } from "../state/state";
import { stored } from "../ui/stored";
import { TreeRow } from "../ui/TreeRow";
import { Opened } from "../ui/useOpened";
import { ComposerBar } from "./ComposerBar";
import { sizeName } from "./document";
import { type MapEntry, useMakeMap, useMapChange, useMaps } from "./queries";
import { type Sorting, sorted, viewOf } from "./shelf";

const t = en.composer;
const sorting = stored<Sorting>("geodacat.mapSort", "changed");

/** All maps, or those of one project, with the projects beside them. */
export function MapList() {
  const [{ mapsIn }] = useAppState();
  const { may_change } = useAccess();
  const maps = useMaps();
  const projects = useProjects().data;
  const make = useMakeMap();
  const by = sorting.use();
  const [text, setText] = useState("");
  const [picked, setPicked] = useState<ReadonlySet<string>>(new Set());
  const all = maps.data ?? [];
  const view = viewOf(all, projects, mapsIn, text);
  const shown = sorted(view.maps, by);
  // Only what is in sight can be meant by an action.
  const chosen = shown.filter((map) => picked.has(map.uid)).map((map) => map.uid);
  const pick = (uid: string) => {
    const next = new Set(chosen);
    if (!next.delete(uid)) next.add(uid);
    setPicked(next);
  };
  return (
    <main className="composer map-list">
      <ComposerBar>
        <h2>{t.list}</h2>
        {all.length > 0 && (
          <>
            <label className="search map-search">
              <Search size={14} aria-hidden="true" />
              <input
                type="search"
                aria-label={en.maps.find}
                placeholder={en.maps.find}
                value={text}
                onChange={(event) => setText(event.target.value)}
              />
            </label>
            <label className="sort">
              {en.results.sort}
              <select value={by} onChange={(event) => sorting.set(event.target.value as Sorting)}>
                <option value="changed">{en.maps.byChange}</option>
                <option value="name">{en.maps.byName}</option>
              </select>
            </label>
          </>
        )}
        <span className="spacer" />
        {may_change && (
          <button
            type="button"
            onClick={() => make.mutate({ what: null, project: view.project?.id })}
            disabled={make.isPending}
          >
            <Plus size={15} /> {t.new}
          </button>
        )}
      </ComposerBar>
      <div className="map-list-body">
        <Places maps={all} />
        <section className="map-shelf" aria-label={view.trail?.join(" / ") ?? en.maps.all}>
          <header>
            <h3 className="trail">{view.trail?.join(" / ") ?? en.maps.all}</h3>
            <p className="quiet" aria-live="polite">
              {maps.data && en.maps.count(shown.length)}
            </p>
          </header>
          {maps.error && (
            <p className="bad pad" role="alert">
              {maps.error.message}
            </p>
          )}
          {maps.data && shown.length === 0 && (
            <p className="quiet pad">
              {text.trim() && view.here > 0
                ? en.maps.noMatch
                : all.length === 0
                  ? t.none
                  : view.project
                    ? en.maps.emptyProject
                    : en.maps.allInProjects}
            </p>
          )}
          <ul className={chosen.length > 0 ? "map-cards picking" : "map-cards"}>
            {shown.map((entry) => (
              <MapCard
                key={entry.uid}
                entry={entry}
                // Where it is only needs saying when that is not clear from the list itself.
                place={entry.project === (view.project?.id ?? null) ? null : view.placeOf(entry)}
                mayChange={may_change}
                picked={chosen.includes(entry.uid)}
                onPick={() => pick(entry.uid)}
                together={chosen.includes(entry.uid) ? chosen : [entry.uid]}
              />
            ))}
          </ul>
          {may_change && chosen.length > 0 && (
            <PickedMaps maps={shown.filter((map) => chosen.includes(map.uid))} onDone={setPicked} />
          )}
        </section>
      </div>
    </main>
  );
}

/** Where to look: everywhere, in a project, or among those that are in none. */
function Places({ maps }: { maps: MapEntry[] }) {
  const [{ mapsIn }, dispatch] = useAppState();
  const { may_change } = useAccess();
  const projects = useProjects().data ?? [];
  const opened = useState<ReadonlySet<string>>(new Set());
  const move = useMoveMaps();
  const out = useDrop({ maps: (uids) => move.mutate({ maps: uids, project: null }) });
  const go = (place: typeof mapsIn) =>
    dispatch({ do: "workspace", workspace: "maps", mapsIn: place });
  const loose = maps.filter((map) => map.project === null).length;
  return (
    <nav className="map-places" aria-label={en.projects.title}>
      <ul className="tree">
        <li>
          <TreeRow
            icon={<Files size={15} />}
            name={en.maps.all}
            count={maps.length}
            current={mapsIn === null}
            onSelect={() => go(null)}
          />
        </li>
        {projects.length > 0 && (
          <li>
            <TreeRow
              icon={<SquareDashed size={15} />}
              name={en.maps.loose}
              count={loose}
              current={mapsIn === "none"}
              onSelect={() => go("none")}
              drop={may_change ? out : undefined}
            />
          </li>
        )}
      </ul>
      <header>
        <h3>{en.projects.title}</h3>
        {may_change && <NewProject />}
      </header>
      {projects.length === 0 ? (
        <p className="quiet pad">{en.maps.noProjects}</p>
      ) : (
        <Opened value={opened}>
          <ul className="tree">
            <ProjectTree projects={projects} of="maps" />
          </ul>
        </Opened>
      )}
    </nav>
  );
}

interface CardProps {
  entry: MapEntry;
  place: string | null;
  mayChange: boolean;
  picked: boolean;
  onPick: () => void;
  /** The maps that go along when this card is dragged. */
  together: string[];
}

function MapCard({ entry, place, mayChange, picked, onPick, together }: CardProps) {
  const [, dispatch] = useAppState();
  const change = useMapChange();
  const move = useMoveMaps();
  const open = () => dispatch({ do: "workspace", workspace: "maps", map: entry.uid });
  const size = sizeName(entry.width, entry.height);
  return (
    <li
      className={picked ? "map-card marked" : "map-card"}
      draggable={mayChange}
      onDragStart={(event) => dragMaps(event, together)}
    >
      {mayChange && (
        <input
          type="checkbox"
          className="map-pick"
          aria-label={en.maps.pick(entry.name)}
          checked={picked}
          onChange={onPick}
        />
      )}
      <button type="button" className="map-card-open" onClick={open}>
        <span className="sheet">
          <img
            loading="lazy"
            alt=""
            draggable={false}
            src={`/api/maps/${entry.uid}/picture?v=${encodeURIComponent(entry.changed_at)}`}
            style={{ aspectRatio: `${entry.width} / ${entry.height}` }}
          />
        </span>
        <strong title={entry.name}>{entry.name}</strong>
        <span className="quiet">
          {[
            size ?? `${Math.round(entry.width)} × ${Math.round(entry.height)} mm`,
            t.layersCount(entry.layers),
          ].join(" · ")}
        </span>
        <span className="quiet">{t.changed(when(entry.changed_at))}</span>
        {place && <span className="map-card-place">{place}</span>}
      </button>
      {mayChange && (
        <span className="map-card-tools">
          <ChooseProject
            className="icon-button"
            label={`${en.maps.move}: ${entry.name}`}
            side="bottom"
            count="maps"
            current={entry.project}
            onChoose={(project) => move.mutate({ maps: [entry.uid], project })}
          >
            <FolderInput size={14} />
          </ChooseProject>
          <button
            type="button"
            className="icon-button"
            aria-label={`${t.copy}: ${entry.name}`}
            title={t.copy}
            onClick={() => change.mutate({ uid: entry.uid, copy: true })}
          >
            <Copy size={14} />
          </button>
          <button
            type="button"
            className="icon-button"
            aria-label={`${t.remove}: ${entry.name}`}
            title={t.remove}
            onClick={() => change.mutate({ uid: entry.uid, remove: true })}
          >
            <Trash2 size={14} />
          </button>
        </span>
      )}
    </li>
  );
}

/** What can be done with several maps at once. */
function PickedMaps({
  maps,
  onDone,
}: {
  maps: MapEntry[];
  onDone: (picked: ReadonlySet<string>) => void;
}) {
  const move = useMoveMaps();
  const remove = useRemoveMaps();
  const uids = maps.map((map) => map.uid);
  const done = { onSuccess: () => onDone(new Set()) };
  const shared = maps.every((map) => map.project === maps[0]?.project) ? maps[0]?.project : null;
  return (
    <div className="selection-bar" role="toolbar" aria-label={en.maps.withPicked}>
      <strong aria-live="polite">{en.maps.count(maps.length)}</strong>
      <ChooseProject
        className="plain"
        count="maps"
        current={shared ?? (maps.some((map) => map.project !== null) ? -1 : null)}
        onChoose={(project) => move.mutate({ maps: uids, project }, done)}
      >
        <FolderInput size={15} /> {en.maps.move}
      </ChooseProject>
      <button
        type="button"
        className="plain"
        disabled={remove.isPending}
        onClick={() => remove.mutate({ maps: uids }, done)}
      >
        <Trash2 size={14} /> {t.remove}
      </button>
      <button
        type="button"
        className="icon-button"
        aria-label={en.selection.clear}
        title={en.selection.clear}
        onClick={() => onDone(new Set())}
      >
        <X size={15} />
      </button>
    </div>
  );
}
