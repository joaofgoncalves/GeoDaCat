import { Circle, Image, Maximize, Pentagon, Ruler, ScanEye, Square } from "lucide-react";
import {
  Map as MapLibre,
  type MapMouseEvent,
  Marker,
  NavigationControl,
  type RasterTileSource,
  ScaleControl,
  setWorkerUrl,
} from "maplibre-gl";
import "maplibre-gl/dist/maplibre-gl.css";
import workerUrl from "maplibre-gl/dist/maplibre-gl-worker.mjs?worker&url";
import { type ReactNode, useCallback, useEffect, useRef, useState } from "react";
import { flushSync } from "react-dom";
import type { MapAnswer } from "../api/client";
import { useDataset, useMap, useRowShape } from "../api/queries";
import { previewUrl } from "../format";
import { en, number } from "../i18n/en";
import { useBasemaps } from "../online/queries";
import { ownBackgrounds, tilesOf } from "../online/shown";
import { usePlace } from "../organise/queries";
import { PaneButtons } from "../shell/PaneButtons";
import { hovered, onHover, setHovered } from "../state/hover";
import { useAppState } from "../state/state";
import { useDark } from "../ui/theme";
import { AreaFile } from "./AreaFile";
import { AreaPanel } from "./AreaPanel";
import { askAgain } from "./again";
import { Basemaps } from "./Basemaps";
import { chosenBackground, isDarkBackground, offlineStyle, styleOf, withNames } from "./basemap";
import { type Bounds, setCamera, setMapView } from "./camera";
import { boundsOf, boundsOfShape, cornersOf, draw, ringOf, type Tool } from "./draw";
import { ImageOnMap } from "./ImageOnMap";
import { LayerOnMap } from "./LayerOnMap";
import { addLayers, FILL, SHAPES, showArea, showFeature, showPreview, showShapes } from "./layers";

import { type Measured, measure } from "./measure";
import { Position } from "./Position";
import { asking, WebLayers } from "./WebLayers";

setWorkerUrl(workerUrl);

type View = [number, number, number, number];

const t = en.map;
const SMALL = 14; // pixels; a smaller selected footprint gets a pin
const PREVIEW_KEY = "geodacat.previewOnMap";
const TOOLS = { box: Square, polygon: Pentagon, circle: Circle };

/** Over the antimeridian, west is greater than east in the answers of the server. */
function unbroken([west = 0, south = 0, east = 0, north = 0]: Bounds): View {
  return [west, south, east < west ? east + 360 : east, north];
}

/** Web maps end before the poles. */
function fit(map: MapLibre, bounds: Bounds, animate: boolean) {
  const [west, south, east, north] = unbroken(bounds);
  map.fitBounds([west, Math.max(-80, south), east, Math.min(84, north)], {
    padding: 44,
    maxZoom: 15,
    animate,
    duration: 600,
  });
}

function inView(map: MapLibre, bounds: Bounds) {
  const [west, south, east, north] = unbroken(bounds);
  const view = map.getBounds();
  const across = west < view.getEast() && east > view.getWest();
  return across && south < view.getNorth() && north > view.getSouth();
}

/** Goes nearer when the image is small on the map, but never away from a part of it. */
function fitCloser(map: MapLibre, bounds: Bounds) {
  const camera = map.cameraForBounds(unbroken(bounds));
  if (camera?.zoom && camera.zoom > map.getZoom() + 0.5) fit(map, bounds, true);
}

function viewOf(map: MapLibre): View {
  const b = map.getBounds();
  const round = (value: number) => Number(value.toFixed(5));
  const lon = (value: number) => round(Math.max(-540, Math.min(540, value)));
  return [lon(b.getWest()), round(b.getSouth()), lon(b.getEast()), round(b.getNorth())];
}

export default function SearchMap({ isShown }: { isShown: boolean }) {
  const box = useRef<HTMLDivElement>(null);
  const map = useRef<MapLibre | null>(null);
  // The number of the loaded style. Each one starts empty. 0 while the next one is loading, when
  // nothing can be added to the map.
  const [ready, setReady] = useState(0);
  const styles = useRef(0);
  const [isUp, setUp] = useState(false);
  const [view, setView] = useState<View | null>(null);
  const [width, setWidth] = useState(1000);
  const [tool, setTool] = useState<Tool | null>(null);
  const [measuring, setMeasuring] = useState(false);
  const [measured, setMeasured] = useState<Measured | null>(null);
  const toolNow = useRef<Tool | "measure" | null>(null);
  toolNow.current = tool ?? (measuring ? "measure" : null);
  const background = chosenBackground.use();
  const names = withNames.use();
  const own = ownBackgrounds.use().find((one) => background === `layer:${one.uid}`);
  const basemaps = useBasemaps();
  const [overlay, setOverlay] = useState(() => localStorage.getItem(PREVIEW_KEY) !== "false");
  const [state, dispatch] = useAppState();
  const isDark = useDark();
  const onDark = isDarkBackground(background, isDark);
  const darkNow = useRef(onDark);
  darkNow.current = onDark;
  const { mutate: place } = usePlace();
  const { placing } = state;
  const imageNow = useRef(state.image);
  imageNow.current = state.image;
  const placingNow = useRef(placing);
  placingNow.current = placing;
  useEffect(() => {
    if (placing) setTool("box");
  }, [placing]);
  const details = useDataset(state.selected).data;
  const selected = details?.uid === state.selected ? details : undefined;
  const answer = useMap(view, width, isShown).data;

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
    made.addControl(new ScaleControl({ maxWidth: 110 }), "bottom-left");
    map.current = made;
    made.on("style.load", () => {
      addLayers(made, darkNow.current);
      styles.current += 1;
      setReady(styles.current);
      setUp(true);
    });
    made.on("moveend", () => {
      const next = viewOf(made);
      setView(next);
      setMapView(next);
      dispatch({ do: "moved", box: next });
    });
    const under = (event: MapMouseEvent): string | null =>
      (made.getLayer(FILL) &&
        made.queryRenderedFeatures(event.point, { layers: [FILL] })[0]?.properties.uid) ||
      null;
    made.on("mousemove", (event) => {
      if (toolNow.current) return;
      const uid = imageNow.current || asking.on ? null : under(event);
      made.getCanvas().style.cursor = uid ? "pointer" : "";
      setHovered(uid);
    });
    made.on("mouseout", () => setHovered(null));
    made.on("click", (event) => {
      // Over an open image, a click asks for its values.
      const isTaken = toolNow.current || imageNow.current || asking.on;
      const uid = isTaken ? null : under(event);
      if (uid) dispatch({ do: "select", uid });
    });
    setCamera((bounds) => fit(made, bounds, true));
    const observer = new ResizeObserver(([entry]) => {
      made.resize();
      if (entry) setWidth(Math.max(50, Math.round(entry.contentRect.width / 100) * 100));
    });
    observer.observe(box.current);
    return () => {
      observer.disconnect();
      setCamera(null);
      setMapView(null);
      map.current = null;
      made.remove();
    };
  }, [dispatch]);

  const ownTiles = own && tilesOf(own, window.location.origin, devicePixelRatio > 1.2);
  const ownCredit = own?.credit ?? "";
  useEffect(() => {
    if (!basemaps) return;
    let current = true;
    const load = async () => {
      let style = null;
      try {
        const kept = ownTiles ? { tiles: ownTiles, credit: ownCredit } : undefined;
        style = await styleOf(background, { basemaps, isDark, names, own: kept });
      } catch {
        if (current) dispatch({ do: "notify", text: t.fallback, minor: true });
      }
      style ??= await offlineStyle(isDark);
      if (!current || !map.current) return;
      flushSync(() => setReady(0)); // before the map is empty, not with the next drawing
      map.current?.setStyle(style, { diff: false });
    };
    load();
    return () => {
      current = false;
    };
  }, [background, basemaps, names, ownTiles, ownCredit, isDark, dispatch]);

  // A background of pictures, as of a web service, should not keep its holes either.
  useEffect(() => {
    const address = ready && map.current?.getSource<RasterTileSource>("picture")?.tiles[0];
    if (map.current && address) return askAgain(map.current, "picture", address).stop;
  }, [ready]);

  useEffect(() => {
    if (map.current && ready) showShapes(map.current, answer?.shapes ?? []);
  }, [ready, answer]);

  useCells(map, ready, answer);

  useEffect(() => {
    if (!map.current || !ready) return;
    showArea(map.current, state.area && !state.follow ? ringOf(state.area) : null);
  }, [ready, state.area, state.follow]);

  // Move only when the user asks for something else, not when a scan adds to the results.
  const asked = JSON.stringify([
    state.place,
    state.text,
    state.choices,
    state.years,
    state.days,
    state.fileDates,
    state.rough,
    state.follow ? null : state.area,
    state.pictures,
  ]);
  const fitted = useRef<string | null>(null);
  const bounds = answer?.bounds;
  useEffect(() => {
    const made = map.current;
    if (!made || !ready || fitted.current === asked || state.follow) return;
    const ring = state.area && ringOf(state.area);
    const target = ring ? boundsOf(ring) : bounds;
    if (!target) return;
    fit(made, target, fitted.current !== null);
    fitted.current = asked;
  }, [ready, bounds, asked, state.area, state.follow]);

  useEffect(() => {
    const made = map.current;
    if (!made || !ready) return;
    let last: string | null = null;
    return onHover(() => {
      if (!made.getSource(SHAPES)) return;
      if (last) made.removeFeatureState({ source: SHAPES, id: last }, "hover");
      last = hovered();
      if (last) made.setFeatureState({ source: SHAPES, id: last }, { hover: true });
    });
  }, [ready]);

  useEffect(() => {
    const made = map.current;
    const uid = state.selected;
    if (!made || !ready || !uid || !made.getSource(SHAPES)) return;
    made.setFeatureState({ source: SHAPES, id: uid }, { selected: true });
    return () => {
      if (map.current && made.getSource(SHAPES)) {
        made.removeFeatureState({ source: SHAPES, id: uid }, "selected");
      }
    };
  }, [ready, state.selected]);

  // Bring the selected dataset into sight, and mark it when it is too small to see.
  const target = selected?.bounds;
  useEffect(() => {
    if (map.current && target && !inView(map.current, target)) fit(map.current, target, true);
  }, [target]);
  useEffect(() => {
    const made = map.current;
    if (!made || !target || !view) return;
    const [west, south, east, north] = unbroken(target);
    if (made.project([west, south]).dist(made.project([east, north])) > SMALL) return;
    const pin = new Marker({ color: "#0a6670", scale: 0.7 })
      .setLngLat([(west + east) / 2, (south + north) / 2])
      .addTo(made);
    return () => {
      pin.remove();
    };
  }, [target, view]);

  const shape = useRowShape();
  useEffect(() => {
    const made = map.current;
    if (!made || !ready) return;
    showFeature(made, shape);
    const around = shape && boundsOfShape(shape);
    if (around && !inView(made, around)) fit(made, around, true);
  }, [ready, shape]);

  const corners = selected?.preview === "ready" ? selected.corners : null;
  const url = selected ? previewUrl(selected) : "";
  useEffect(() => {
    const made = map.current;
    if (!made || !ready) return;
    const isShown = overlay && corners && !state.image?.isVector;
    showPreview(made, isShown ? { url: window.location.origin + url, corners } : null);
  }, [ready, overlay, corners, url, state.image]);

  // While somebody looks closer, the outlines of everything else step back.
  const isLooking = state.image !== null;
  useEffect(() => {
    const made = map.current;
    if (!made || !ready || !made.getLayer(FILL)) return;
    for (const layer of [FILL, "footprints-line"]) {
      made.setLayoutProperty(layer, "visibility", isLooking ? "none" : "visible");
    }
  }, [ready, isLooking]);

  useEffect(() => {
    const made = map.current;
    if (!made || !tool) return;
    return draw(made, tool, {
      sketch: (ring) => showArea(made, ring && ring.length > 1 ? ring : null),
      done: (area) => {
        setTool(null);
        const target = placingNow.current;
        dispatch({ do: "placing", target: null });
        if (!area) return;
        if (target) place({ what: { uids: [target.uid] }, crs: null, ring: cornersOf(area) });
        else dispatch({ do: "area", area });
      },
    });
  }, [tool, dispatch, place]);

  useEffect(() => {
    const made = map.current;
    if (!made || !ready || !measuring) return;
    return measure(made, {
      sketch: (points) => showFeature(made, points && { type: "LineString", coordinates: points }),
      changed: setMeasured,
      done: () => setMeasuring(false),
    });
  }, [ready, measuring]);

  const switchOverlay = () => {
    localStorage.setItem(PREVIEW_KEY, String(!overlay));
    setOverlay(!overlay);
  };
  const fitImage = useCallback((bounds: Bounds) => {
    if (map.current && !inView(map.current, bounds)) fit(map.current, bounds, true);
    else if (map.current) fitCloser(map.current, bounds);
  }, []);
  const fitTo = useCallback((bounds: Bounds) => {
    if (map.current) fit(map.current, bounds, true);
  }, []);

  return (
    <section className="map" aria-label={t.label}>
      <div className="map-canvas" ref={box} />
      {isUp && map.current && <Position map={map.current} />}
      {isUp && map.current && state.image?.isVector && !tool && !measuring && (
        <LayerOnMap
          key={state.image.uid}
          map={map.current}
          ready={ready}
          layer={state.image}
          bounds={details?.uid === state.image.uid ? details.bounds : null}
          onFit={fitImage}
        />
      )}
      {isUp && map.current && state.image && !state.image.isVector && !tool && !measuring && (
        <ImageOnMap
          key={state.image.uid}
          map={map.current}
          ready={ready}
          image={state.image}
          onFit={fitImage}
        />
      )}
      <div className="map-corner">
        <PaneButtons pane="map" />
      </div>
      <div className="map-tools">
        <fieldset>
          <legend className="hidden">{t.tools}</legend>
          {(Object.keys(TOOLS) as Tool[]).map((name) => {
            const Icon = TOOLS[name];
            return (
              <ToolButton
                key={name}
                label={t[name]}
                pressed={tool === name}
                onClick={() => {
                  setMeasuring(false);
                  setTool(tool === name ? null : name);
                }}
              >
                <Icon size={15} />
              </ToolButton>
            );
          })}
          <ToolButton
            label={t.follow}
            pressed={state.follow}
            onClick={() => {
              dispatch({ do: "follow", on: !state.follow });
              if (!state.follow && view) dispatch({ do: "moved", box: view });
            }}
          >
            <ScanEye size={15} />
          </ToolButton>
          <AreaFile />
        </fieldset>
        <div>
          <ToolButton
            label={t.everything}
            disabled={!bounds}
            onClick={() => bounds && map.current && fit(map.current, bounds, true)}
          >
            <Maximize size={15} />
          </ToolButton>
          <ToolButton
            label={en.measure.tool}
            pressed={measuring}
            onClick={() => {
              setTool(null);
              setMeasuring(!measuring);
            }}
          >
            <Ruler size={15} />
          </ToolButton>
          <ToolButton label={t.preview} pressed={overlay} onClick={switchOverlay}>
            <Image size={15} />
          </ToolButton>
          <Basemaps />
        </div>
      </div>
      {placing ? (
        <p className="map-note placing" role="status">
          {en.place.drawing(placing.name)}
          <button
            type="button"
            className="text-button"
            onClick={() => {
              setTool(null);
              dispatch({ do: "placing", target: null });
            }}
          >
            {en.cancel}
          </button>
        </p>
      ) : measuring ? (
        <p className="map-note" role="status">
          {measured ? en.measure.result(measured.length, measured.area) : en.measure.start}
        </p>
      ) : tool ? (
        <p className="map-note" role="status">
          {t.drawing[tool]}
        </p>
      ) : null}
      <div className="map-left">
        {!placing && !measuring && !tool && <AreaPanel />}
        {map.current && <WebLayers map={map.current} ready={ready} onFit={fitTo} />}
      </div>
      {answer && !bounds && !state.area && <p className="map-note">{t.none}</p>}
    </section>
  );
}

interface ToolProps {
  label: string;
  pressed?: boolean;
  disabled?: boolean;
  onClick: () => void;
  children: ReactNode;
}

function ToolButton({ label, pressed, disabled, onClick, children }: ToolProps) {
  return (
    <button
      type="button"
      className="icon-button"
      title={label}
      aria-label={label}
      aria-pressed={pressed}
      disabled={disabled}
      onClick={onClick}
    >
      {children}
    </button>
  );
}

/** Buttons with a number where datasets are too small to draw. */
function useCells(map: { current: MapLibre | null }, ready: number, answer: MapAnswer | undefined) {
  const [, dispatch] = useAppState();
  useEffect(() => {
    const made = map.current;
    if (!made || !ready) return;
    const markers = (answer?.cells ?? []).map((cell) => {
      const button = document.createElement("button");
      button.type = "button";
      button.className = cell.uid ? "cell one" : "cell";
      button.textContent = cell.uid ? "" : number(cell.count);
      button.title = cell.uid ? t.one : t.group(cell.count);
      button.ariaLabel = button.title;
      if (!cell.uid) {
        const size = 24 + Math.min(22, Math.log10(cell.count) * 8);
        button.style.minWidth = `${size}px`;
        button.style.height = `${size}px`;
      }
      button.addEventListener("click", (event) => {
        event.stopPropagation();
        if (cell.uid) dispatch({ do: "select", uid: cell.uid });
        else fit(made, cell.bounds, true);
      });
      return new Marker({ element: button }).setLngLat([cell.lon, cell.lat]).addTo(made);
    });
    return () => {
      for (const marker of markers) marker.remove();
    };
  }, [map, ready, answer, dispatch]);
}
