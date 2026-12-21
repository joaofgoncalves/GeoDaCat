import { Copy, Plus, Trash2 } from "lucide-react";
import { en, when } from "../i18n/en";
import { useAccess } from "../network/access";
import { useAppState } from "../state/state";
import { ComposerBar } from "./ComposerBar";
import { sizeName } from "./document";
import { MapEditor } from "./MapEditor";
import { type MapEntry, useMakeMap, useMapChange, useMaps } from "./queries";

const t = en.composer;

/** The workspace for maps: the list of them, or the one that is open. */
export default function Composer() {
  const [{ map }] = useAppState();
  return map ? <MapEditor key={map} uid={map} /> : <MapList />;
}

function MapList() {
  const maps = useMaps();
  const make = useMakeMap();
  const { may_change } = useAccess();
  return (
    <main className="composer map-list">
      <ComposerBar>
        <h2>{t.list}</h2>
        <span className="spacer" />
        {may_change && (
          <button type="button" onClick={() => make.mutate(null)} disabled={make.isPending}>
            <Plus size={15} /> {t.new}
          </button>
        )}
      </ComposerBar>
      {maps.error && (
        <p className="bad pad" role="alert">
          {maps.error.message}
        </p>
      )}
      {maps.data?.length === 0 && <p className="quiet pad">{t.none}</p>}
      <ul className="map-cards">
        {maps.data?.map((entry) => (
          <MapCard key={entry.uid} entry={entry} mayChange={may_change} />
        ))}
      </ul>
    </main>
  );
}

function MapCard({ entry, mayChange }: { entry: MapEntry; mayChange: boolean }) {
  const [, dispatch] = useAppState();
  const change = useMapChange();
  const open = () => dispatch({ do: "workspace", workspace: "maps", map: entry.uid });
  const size = sizeName(entry.width, entry.height);
  return (
    <li className="map-card">
      <button type="button" className="map-card-open" onClick={open}>
        <span className="sheet">
          <img
            loading="lazy"
            alt=""
            src={`/api/maps/${entry.uid}/picture?v=${encodeURIComponent(entry.changed_at)}`}
            style={{ aspectRatio: `${entry.width} / ${entry.height}` }}
          />
        </span>
        <strong>{entry.name}</strong>
        <span className="quiet">
          {[
            size ?? `${Math.round(entry.width)} × ${Math.round(entry.height)} mm`,
            t.layersCount(entry.layers),
          ].join(" · ")}
        </span>
        <span className="quiet">{t.changed(when(entry.changed_at))}</span>
      </button>
      {mayChange && (
        <span className="map-card-tools">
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
