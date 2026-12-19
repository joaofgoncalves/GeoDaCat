import { Globe, Maximize, WifiOff } from "lucide-react";
import {
  type ExpressionSpecification,
  type GeoJSONSource,
  Map as MapLibre,
  type MapMouseEvent,
  NavigationControl,
  setWorkerUrl,
} from "maplibre-gl";
import "maplibre-gl/dist/maplibre-gl.css";
import workerUrl from "maplibre-gl/dist/maplibre-gl-worker.mjs?worker&url";
import { useCallback, useEffect, useRef, useState } from "react";
import type { Footprints } from "../api/client";
import { useDataset, useFootprints } from "../api/queries";
import { en } from "../i18n/en";
import { hovered, onHover, setHovered } from "../state/hover";
import { useAppState } from "../state/state";
import { type Basemap, chooseBasemap, chosenBasemap, offlineStyle, onlineStyle } from "./basemap";
import { type Bounds, setCamera } from "./camera";

setWorkerUrl(workerUrl);

const SOURCE = "footprints";
const FILL = "footprints-fill";
const t = en.map;
const EMPTY: Footprints = { type: "FeatureCollection", features: [], total: 0, bounds: null };

// The type colours of theme.css. The map cannot read CSS variables.
const colour: ExpressionSpecification = [
  "match",
  ["get", "kind"],
  "raster",
  "#a85b08",
  "vector",
  "#2f66cf",
  "#4b5b6b",
];
const has = (state: string): ExpressionSpecification => [
  "boolean",
  ["feature-state", state],
  false,
];

/** The API description does not spell out the shapes. */
const geoJson = (data: Footprints) => data as unknown as GeoJSON.FeatureCollection;

function addFootprints(map: MapLibre, data: Footprints) {
  if (map.getSource(SOURCE)) return;
  map.addSource(SOURCE, { type: "geojson", data: geoJson(data), promoteId: "uid" });
  map.addLayer({
    id: FILL,
    type: "fill",
    source: SOURCE,
    paint: {
      "fill-color": colour,
      "fill-opacity": ["case", has("selected"), 0.2, has("hover"), 0.2, 0.05],
    },
  });
  map.addLayer({
    id: "footprints-line",
    type: "line",
    source: SOURCE,
    paint: { "line-color": colour, "line-width": ["case", has("hover"), 2.5, 1.2] },
  });
  map.addLayer({
    id: "footprints-selected",
    type: "line",
    source: SOURCE,
    paint: { "line-color": "#0a6670", "line-width": ["case", has("selected"), 3.5, 0] },
  });
}

/** Web maps end before the poles. */
function fit(map: MapLibre, bounds: Bounds, animate: boolean) {
  const [west = 0, south = 0, east = 0, north = 0] = bounds;
  map.fitBounds([west, Math.max(-80, south), east, Math.min(84, north)], {
    padding: 36,
    maxZoom: 15,
    animate,
    duration: 600,
  });
}

function inView(map: MapLibre, [west = 0, south = 0, east = 0, north = 0]: Bounds) {
  const view = map.getBounds();
  const across = west < view.getEast() && east > view.getWest();
  return across && south < view.getNorth() && north > view.getSouth();
}

function viewOf(map: MapLibre): string {
  const b = map.getBounds();
  return [b.getWest(), b.getSouth(), b.getEast(), b.getNorth()].map((v) => v.toFixed(4)).join();
}

export default function FootprintMap() {
  const box = useRef<HTMLDivElement>(null);
  const map = useRef<MapLibre | null>(null);
  const latest = useRef<Footprints>(EMPTY);
  const [ready, setReady] = useState(0); // counts loaded styles; each one starts empty
  const [view, setView] = useState<string | null>(null);
  const [basemap, setBasemap] = useState<Basemap>(chosenBasemap);
  const [state, dispatch] = useAppState();
  const selected = useDataset(state.selected).data;

  // All footprints if there are few, otherwise those in view.
  const all = useFootprints(null);
  const tooMany = (all.data?.total ?? 0) > (all.data?.features.length ?? 0);
  const near = useFootprints(view, tooMany && view !== null);
  const shown = (tooMany && view !== null ? near.data : undefined) ?? all.data ?? EMPTY;

  useEffect(() => {
    if (!box.current) return;
    const made = new MapLibre({
      container: box.current,
      style: { version: 8, sources: {}, layers: [] },
      center: [0, 25],
      zoom: 1,
      attributionControl: { compact: true },
      dragRotate: false,
      pitchWithRotate: false,
    });
    made.touchZoomRotate.disableRotation();
    made.addControl(new NavigationControl({ showCompass: false }), "top-right");
    map.current = made;
    made.on("style.load", () => {
      addFootprints(made, latest.current);
      setReady((n) => n + 1);
    });
    made.on("moveend", () => setView(viewOf(made)));
    const under = (event: MapMouseEvent): string | null =>
      (made.getLayer(FILL) &&
        made.queryRenderedFeatures(event.point, { layers: [FILL] })[0]?.properties.uid) ||
      null;
    made.on("mousemove", (event) => {
      const uid = under(event);
      made.getCanvas().style.cursor = uid ? "pointer" : "";
      setHovered(uid);
    });
    made.on("mouseout", () => setHovered(null));
    made.on("click", (event) => {
      const uid = under(event);
      if (uid) dispatch({ do: "select", uid });
    });
    setCamera((bounds) => fit(made, bounds, true));
    const observer = new ResizeObserver(() => made.resize());
    observer.observe(box.current);
    return () => {
      observer.disconnect();
      setCamera(null);
      map.current = null;
      made.remove();
    };
  }, [dispatch]);

  useEffect(() => {
    let current = true;
    const load = async () => {
      let style = null;
      if (basemap === "online") {
        try {
          style = await onlineStyle();
        } catch {
          if (current) dispatch({ do: "notify", text: t.fallback });
        }
      }
      style ??= await offlineStyle();
      if (current) map.current?.setStyle(style, { diff: false });
    };
    load();
    return () => {
      current = false;
    };
  }, [basemap, dispatch]);

  useEffect(() => {
    latest.current = shown;
    map.current?.getSource<GeoJSONSource>(SOURCE)?.setData(geoJson(shown));
  }, [shown]);

  // Move only when the user chose other data, not when a scan adds to it.
  const chosen = JSON.stringify([state.place, state.kinds, state.text]);
  const fitted = useRef<string | null>(null);
  const bounds = all.data?.bounds;
  useEffect(() => {
    if (!ready || !bounds || !map.current || fitted.current === chosen) return;
    fit(map.current, bounds, fitted.current !== null);
    fitted.current = chosen;
  }, [ready, bounds, chosen]);

  useEffect(() => {
    const made = map.current;
    if (!made || !ready) return;
    let last: string | null = null;
    return onHover(() => {
      if (!made.getSource(SOURCE)) return;
      if (last) made.removeFeatureState({ source: SOURCE, id: last }, "hover");
      last = hovered();
      if (last) made.setFeatureState({ source: SOURCE, id: last }, { hover: true });
    });
  }, [ready]);

  useEffect(() => {
    const made = map.current;
    const uid = state.selected;
    if (!made || !ready || !uid || !made.getSource(SOURCE)) return;
    made.setFeatureState({ source: SOURCE, id: uid }, { selected: true });
    return () => {
      if (map.current && made.getSource(SOURCE)) {
        made.removeFeatureState({ source: SOURCE, id: uid }, "selected");
      }
    };
  }, [ready, state.selected]);

  useEffect(() => {
    const target = selected?.uid === state.selected ? selected?.bounds : null;
    if (map.current && target && !inView(map.current, target)) fit(map.current, target, true);
  }, [selected, state.selected]);

  const switchBasemap = useCallback(() => {
    const next = basemap === "online" ? "offline" : "online";
    chooseBasemap(next);
    setBasemap(next);
  }, [basemap]);

  const other = basemap === "online" ? t.offline : t.online;
  return (
    <section className="map" aria-label={t.label}>
      <div className="map-canvas" ref={box} />
      <div className="map-buttons">
        <button
          type="button"
          className="icon-button"
          title={t.everything}
          aria-label={t.everything}
          disabled={!bounds}
          onClick={() => bounds && map.current && fit(map.current, bounds, true)}
        >
          <Maximize size={15} />
        </button>
        <button
          type="button"
          className="icon-button"
          title={other}
          aria-label={other}
          onClick={switchBasemap}
        >
          {basemap === "online" ? <WifiOff size={15} /> : <Globe size={15} />}
        </button>
      </div>
      {all.data?.total === 0 && <p className="map-note">{t.none}</p>}
      {shown.total > shown.features.length && (
        <p className="map-note">{t.some(shown.features.length, shown.total)}</p>
      )}
    </section>
  );
}
