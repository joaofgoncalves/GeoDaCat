import { useId, useSyncExternalStore } from "react";
import { en } from "../i18n/en";
import { BasemapCard } from "../map/BasemapCard";
import type { MapFrame } from "./document";

const t = en.composer;
const KEY = "geodacat.online-basemaps";
const listeners = new Set<() => void>();

function subscribe(listener: () => void) {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

/** Asked once, when an online basemap is chosen for the first time, and kept in this browser. */
const answer = () => localStorage.getItem(KEY);

function decide(yes: boolean) {
  localStorage.setItem(KEY, yes ? "yes" : "no");
  for (const listener of listeners) listener();
}

export function useOnline(): boolean {
  return useSyncExternalStore(subscribe, answer) === "yes";
}

const isOnline = (basemap: MapFrame["basemap"]) => !["none", "outline"].includes(basemap);

export function Basemap({
  frame,
  shade,
  set,
}: {
  frame: MapFrame;
  shade: (() => void) | undefined;
  set: (change: Partial<MapFrame>) => void;
}) {
  const online = useOnline();
  const group = useId();
  return (
    <div className="settings-fields item-settings">
      <fieldset className="basemap-cards">
        <legend>{t.backgroundMap}</legend>
        {Object.entries(t.backgrounds).map(([key, title]) => (
          <BasemapCard
            key={key}
            id={key}
            title={title}
            group={group}
            checked={frame.basemap === key}
            onChoose={() => set({ basemap: key as MapFrame["basemap"] })}
          />
        ))}
      </fieldset>
      {isOnline(frame.basemap) && !online && (
        <div className="notice consent" role="status">
          <p>{t.mapPrivacy}</p>
          <button type="button" onClick={() => decide(true)}>
            {t.allowOnline}
          </button>
        </div>
      )}
      {["streets", "grey", "dark"].includes(frame.basemap) && (
        <label className="check">
          <input
            type="checkbox"
            checked={frame.place_names}
            onChange={(event) => set({ place_names: event.target.checked })}
          />
          {t.placeNames}
        </label>
      )}
      {isOnline(frame.basemap) && online && (
        <label className="check">
          <input type="checkbox" checked onChange={() => decide(false)} />
          {t.onlineMaps}
        </label>
      )}
      {shade && (
        <button type="button" className="plain" onClick={shade}>
          {t.shade}
        </button>
      )}
    </div>
  );
}
