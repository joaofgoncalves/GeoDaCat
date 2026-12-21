import { useSyncExternalStore } from "react";
import { en } from "../i18n/en";
import type { MapFrame } from "./document";

const t = en.composer;
let allowed = false;
const listeners = new Set<() => void>();
function subscribe(listener: () => void) {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}
export function useOnline() {
  return useSyncExternalStore(subscribe, () => allowed);
}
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
    <fieldset className="settings-fields">
      <legend>{t.basemap}</legend>
      <label>
        {t.backgroundMap}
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
      <label className="check">
        <input
          type="checkbox"
          checked={online}
          onChange={(event) => {
            allowed = event.target.checked;
            for (const listener of listeners) listener();
          }}
        />
        {t.onlineMaps}
      </label>
      <small>{t.mapPrivacy}</small>
      {shade && (
        <button type="button" onClick={shade}>
          {t.shade}
        </button>
      )}
    </fieldset>
  );
}
