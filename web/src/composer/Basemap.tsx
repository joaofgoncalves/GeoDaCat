import { useSyncExternalStore } from "react";
import { en } from "../i18n/en";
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
  return (
    <fieldset className="settings-fields item-settings">
      <legend className="hidden">{t.basemap}</legend>
      <label className="field">
        <span>{t.backgroundMap}</span>
        <select
          value={frame.basemap}
          onChange={(e) => set({ basemap: e.target.value as MapFrame["basemap"] })}
        >
          {Object.entries(t.backgrounds).map(([key, title]) => (
            <option key={key} value={key}>
              {title}
            </option>
          ))}
        </select>
      </label>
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
    </fieldset>
  );
}
