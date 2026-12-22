import { useQueries } from "@tanstack/react-query";
import {
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  ChevronUp,
  Eye,
  EyeOff,
  Info,
  Layers,
  SlidersHorizontal,
  X,
} from "lucide-react";
import { type Map as MapLibre, type MapMouseEvent, Popup } from "maplibre-gl";
import { useCallback, useEffect, useId, useState } from "react";
import { createPortal } from "react-dom";
import { api, unwrap } from "../api/client";
import { useDataset } from "../api/queries";
import { en } from "../i18n/en";
import { factsOf } from "../online/facts";
import {
  changed,
  moved,
  ownBackgrounds,
  type ShownLayer,
  scaleAt,
  shownLayers,
  tilesOf,
  without,
} from "../online/shown";
import { fromField, momentsOf, shownTime, stepped, type Times, toField } from "../online/times";
import { useAppState } from "../state/state";
import { stored } from "../ui/stored";
import { chosenBackground, withNames } from "./basemap";
import type { Bounds } from "./camera";
import { PREVIEW } from "./layers";

const t = en.webLayers;
const isOpen = stored("geodacat.webLayersOpen", true);
/** Whether a click on the map asks the layers instead of choosing a dataset. */
const asksPlaces = stored("geodacat.askLayers", true);

/** Set while a click would be answered by a layer. The map looks here first. */
export const asking = { on: false };

interface Props {
  map: MapLibre;
  /** Counts loaded styles. Each one starts without our layers. */
  ready: number;
  onFit: (bounds: Bounds) => void;
}

const idOf = (uid: string) => `web-${uid}`;

/** The layers of web services that lie on the map: their order, look, date and legend. */
export function WebLayers({ map, ready, onFit }: Props) {
  const list = shownLayers.use();
  const open = isOpen.use();
  const asks = asksPlaces.use();
  const names = withNames.use();
  const order = list.map((one) => one.uid).join();
  const [added, setAdded] = useState(0); // counts layers that have come onto the map
  const onAdded = useCallback(() => setAdded((n) => n + 1), []);

  useEffect(() => {
    if (!ready || !added) return;
    const style = map.getStyle();
    const label = names && style.layers.find((one) => one.type === "symbol")?.id;
    let above = label || (map.getLayer(PREVIEW) ? PREVIEW : "area-fill");
    for (const uid of order.split(",")) {
      if (!map.getLayer(idOf(uid)) || !map.getLayer(above)) continue;
      map.moveLayer(idOf(uid), above);
      above = idOf(uid);
    }
  }, [map, ready, order, names, added]);

  if (list.length === 0) return null;
  return (
    <section className="web-layers" aria-label={t.title}>
      <header>
        <button
          type="button"
          className="fold-name"
          aria-expanded={open}
          onClick={() => isOpen.set(!open)}
        >
          <Layers size={14} /> {t.title} <span className="count">{list.length}</span>
          {open ? <ChevronDown size={13} /> : <ChevronUp size={13} />}
        </button>
        <button
          type="button"
          className="icon-button"
          aria-pressed={asks}
          aria-label={t.ask}
          title={t.ask}
          onClick={() => asksPlaces.set(!asks)}
        >
          <Info size={14} />
        </button>
        <button
          type="button"
          className="icon-button"
          aria-label={t.clear}
          title={t.clear}
          onClick={() => shownLayers.set([])}
        >
          <X size={14} />
        </button>
      </header>
      <ul hidden={!open}>
        {list.map((layer, at) => (
          <WebLayer
            key={layer.uid}
            map={map}
            ready={ready}
            layer={layer}
            isFirst={at === 0}
            isLast={at === list.length - 1}
            onFit={onFit}
            onAdded={onAdded}
          />
        ))}
      </ul>
      <Places map={map} list={list} on={asks} />
    </section>
  );
}

interface LayerProps extends Props {
  layer: ShownLayer;
  isFirst: boolean;
  isLast: boolean;
  onAdded: () => void;
}

function WebLayer({ map, ready, layer, isFirst, isLast, onFit, onAdded }: LayerProps) {
  const { uid, visible, opacity, style, time } = layer;
  const { data: dataset, error } = useDataset(uid);
  const [, dispatch] = useAppState();
  const [open, setOpen] = useState(false);
  const [isAway, setAway] = useState(false);
  const facts = factsOf(dataset);
  const set = (change: Partial<ShownLayer>) =>
    shownLayers.set(changed(shownLayers.get(), uid, change));
  const remove = () => shownLayers.set(without(shownLayers.get(), uid));
  const name = dataset ? (dataset.title ?? dataset.name) : layer.name;

  // Somebody has removed it from the catalogue in the meantime.
  const isGone = error !== null && "status" in error && error.status === 404;
  useEffect(() => {
    if (isGone) shownLayers.set(without(shownLayers.get(), uid));
  }, [isGone, uid]);

  const credit = facts?.credit ?? "";
  const lastZoom = facts?.to_zoom ?? 22;
  const box = dataset?.bounds?.join();
  const isKnown = facts !== null;
  useEffect(() => {
    if (!ready || !isKnown) return;
    const id = idOf(uid);
    const [west = -180, south = -90, east = 180, north = 90] = box?.split(",").map(Number) ?? [];
    map.addSource(id, {
      type: "raster",
      tiles: [tilesOf({ uid, style, time }, window.location.origin, devicePixelRatio > 1.2)],
      tileSize: 256,
      maxzoom: lastZoom,
      attribution: escaped(credit),
      // Nothing is asked for outside. Over the antimeridian, west is greater than east.
      ...(west < east && { bounds: [west, Math.max(-85, south), east, Math.min(85, north)] }),
    });
    map.addLayer(
      { id, type: "raster", source: id, paint: { "raster-fade-duration": 150 } },
      map.getLayer("area-fill") ? "area-fill" : undefined,
    );
    onAdded();
    const failed = (event: object) => {
      if ("sourceId" in event && event.sourceId === id) setAway(true);
    };
    const came = (event: { sourceId?: string; tile?: unknown }) =>
      event.sourceId === id && event.tile && setAway(false);
    map.on("error", failed);
    map.on("sourcedata", came);
    return () => {
      map.off("error", failed);
      map.off("sourcedata", came);
      if (!map.getCanvas()?.isConnected || !map.style) return;
      if (map.getLayer(id)) map.removeLayer(id);
      if (map.getSource(id)) map.removeSource(id);
    };
  }, [map, ready, uid, style, time, isKnown, credit, box, lastZoom, onAdded]);
  useEffect(() => {
    if (!ready || !isKnown || !map.getLayer(idOf(uid))) return;
    map.setPaintProperty(idOf(uid), "raster-opacity", opacity);
    map.setLayoutProperty(idOf(uid), "visibility", visible ? "visible" : "none");
  });

  const note = useScaleNote(map, facts?.from_scale, facts?.to_scale);
  const asBackground = () => {
    const kept = ownBackgrounds.get().filter((one) => one.uid !== uid);
    ownBackgrounds.set([...kept, { uid, name, credit, style, time }]);
    chosenBackground.set(`layer:${uid}`);
    remove();
  };
  return (
    <li className={visible ? "" : "unseen"}>
      <div className="web-layer">
        <button
          type="button"
          className="icon-button"
          aria-pressed={visible}
          aria-label={t.see(name)}
          title={visible ? t.hide : t.show}
          onClick={() => set({ visible: !visible })}
        >
          {visible ? <Eye size={14} /> : <EyeOff size={14} />}
        </button>
        <button
          type="button"
          className="name"
          title={name}
          onClick={() => dispatch({ do: "select", uid })}
        >
          {name}
        </button>
        <button
          type="button"
          className="icon-button"
          aria-expanded={open}
          aria-label={t.settings(name)}
          title={t.settings(name)}
          onClick={() => setOpen(!open)}
        >
          <SlidersHorizontal size={13} />
        </button>
        <button
          type="button"
          className="icon-button"
          aria-label={t.remove(name)}
          title={t.remove(name)}
          onClick={remove}
        >
          <X size={13} />
        </button>
      </div>
      {visible && isAway ? (
        <p className="web-note bad">{t.away}</p>
      ) : (
        visible && note && <p className="web-note">{note}</p>
      )}
      {facts?.time && (
        <TimeChoice times={facts.time} time={time} onChange={(v) => set({ time: v })} />
      )}
      {open && (
        <div className="web-settings">
          <label className="line">
            <span>{t.opacity}</span>
            <input
              type="range"
              min={0.05}
              max={1}
              step={0.05}
              value={opacity}
              onChange={(event) => set({ opacity: event.target.valueAsNumber })}
            />
          </label>
          {facts?.styles && facts.styles.length > 1 && (
            <label className="line">
              <span>{t.look}</span>
              <select value={style} onChange={(event) => set({ style: event.target.value })}>
                {facts.styles.map((one, i) => (
                  <option key={one.name} value={i === 0 ? "" : one.name}>
                    {one.title || one.name || t.usual}
                  </option>
                ))}
              </select>
            </label>
          )}
          <Legend key={style} uid={uid} style={style} name={name} />
          <div className="web-actions">
            {dataset?.bounds && (
              <button
                type="button"
                className="text-button"
                onClick={() => dataset.bounds && onFit(dataset.bounds)}
              >
                {t.fit}
              </button>
            )}
            <button type="button" className="text-button" onClick={asBackground}>
              {t.background}
            </button>
            <span className="spacer" />
            <button
              type="button"
              className="icon-button"
              disabled={isFirst}
              aria-label={t.up(name)}
              title={t.up(name)}
              onClick={() => shownLayers.set(moved(shownLayers.get(), uid, -1))}
            >
              <ChevronUp size={14} />
            </button>
            <button
              type="button"
              className="icon-button"
              disabled={isLast}
              aria-label={t.down(name)}
              title={t.down(name)}
              onClick={() => shownLayers.set(moved(shownLayers.get(), uid, 1))}
            >
              <ChevronDown size={14} />
            </button>
          </div>
        </div>
      )}
    </li>
  );
}

/** Credits come from strangers, and the map takes them for HTML. */
const escaped = (text: string) =>
  text.replace(/[&<>"']/g, (sign) => `&#${sign.charCodeAt(0)};`).slice(0, 300);

/** Many layers are only drawn between two scales. An empty map would look like a fault. */
function useScaleNote(map: MapLibre, from?: number, to?: number): string | null {
  const [zoom, setZoom] = useState(() => map.getZoom());
  useEffect(() => {
    const zoomed = () => setZoom(map.getZoom());
    map.on("zoomend", zoomed);
    return () => {
      map.off("zoomend", zoomed);
    };
  }, [map]);
  const scale = scaleAt(zoom);
  if (to && scale > to) return t.closer;
  if (from && scale < from) return t.farther;
  return null;
}

export function TimeChoice({
  times,
  time,
  onChange,
}: {
  times: Times;
  time: string;
  onChange: (time: string) => void;
}) {
  const moments = momentsOf(times);
  const now = time || times.default;
  const go = (by: -1 | 1) => {
    const next = stepped(moments, now, by);
    if (next) onChange(next);
  };
  const { kind } = moments;
  return (
    <div className="time-choice">
      <button
        type="button"
        className="icon-button"
        aria-label={t.earlier}
        title={t.earlier}
        disabled={!stepped(moments, now, -1)}
        onClick={() => go(-1)}
      >
        <ChevronLeft size={14} />
      </button>
      {kind === "list" ? (
        <select value={now} aria-label={t.date} onChange={(event) => onChange(event.target.value)}>
          {!moments.values.includes(now) && <option value={now}>{shownTime(now)}</option>}
          {moments.values.map((value) => (
            <option key={value} value={value}>
              {shownTime(value)}
            </option>
          ))}
        </select>
      ) : (
        <input
          type={moments.withClock ? "datetime-local" : "date"}
          aria-label={t.date}
          value={toField(now, moments.withClock)}
          min={toField(moments.from, moments.withClock)}
          max={toField(moments.to, moments.withClock)}
          onChange={(event) => {
            const next = fromField(event.target.value, moments);
            if (next) onChange(next);
          }}
        />
      )}
      <button
        type="button"
        className="icon-button"
        aria-label={t.later}
        title={t.later}
        disabled={!stepped(moments, now, 1)}
        onClick={() => go(1)}
      >
        <ChevronRight size={14} />
      </button>
    </div>
  );
}

export function Legend({ uid, style, name }: { uid: string; style: string; name: string }) {
  const [isThere, setThere] = useState(true);
  if (!isThere) return null;
  const query = style ? `?style=${encodeURIComponent(style)}` : "";
  return (
    <img
      className="web-legend"
      src={`/api/online/layers/${uid}/legend${query}`}
      alt={t.legend(name)}
      onError={() => setThere(false)}
    />
  );
}

// ---------- asking about a place ----------

interface Asked {
  longitude: number;
  latitude: number;
  zoom: number;
}

function Places({ map, list, on }: { map: MapLibre; list: ShownLayer[]; on: boolean }) {
  const [asked, setAsked] = useState<Asked | null>(null);
  const [box, setBox] = useState<HTMLElement | null>(null);
  const seen = list.filter((one) => one.visible);
  const isOn = on && seen.length > 0;
  useEffect(() => {
    if (!isOn) return;
    asking.on = true;
    const canvas = map.getCanvas();
    canvas.classList.add("probing");
    const clicked = (event: MapMouseEvent) => {
      if (!asking.on) return;
      const { lng, lat } = event.lngLat.wrap();
      setAsked({ longitude: lng, latitude: lat, zoom: Math.round(map.getZoom()) });
    };
    map.on("click", clicked);
    return () => {
      asking.on = false;
      map.off("click", clicked);
      canvas.classList.remove("probing");
      setAsked(null);
    };
  }, [map, isOn]);
  const close = useCallback(() => setAsked(null), []);
  useEffect(() => {
    if (!asked) return;
    const content = document.createElement("div");
    const popup = new Popup({ maxWidth: "320px", className: "place-popup", closeOnClick: false })
      .setLngLat([asked.longitude, asked.latitude])
      .setDOMContent(content)
      .addTo(map);
    popup.on("close", close);
    setBox(content);
    return () => {
      popup.off("close", close);
      popup.remove();
      setBox(null);
    };
  }, [map, asked, close]);
  if (!asked || !box) return null;
  return createPortal(<Answers asked={asked} layers={seen.slice(0, 5)} />, box);
}

function Answers({ asked, layers }: { asked: Asked; layers: ShownLayer[] }) {
  const id = useId();
  const answers = useQueries({
    queries: layers.map(({ uid, style, time }) => ({
      queryKey: ["online", "place", uid, asked, style, time],
      queryFn: () =>
        unwrap(
          api.GET("/api/online/layers/{uid}/place", {
            params: { path: { uid }, query: { ...asked, style, time } },
          }),
        ),
      retry: false,
    })),
  });
  return (
    <div className="place-answers" aria-live="polite">
      {layers.map(({ uid, name }, i) => {
        const answer = answers[i];
        return (
          <section key={uid} aria-labelledby={`${id}-${i}`}>
            <h4 id={`${id}-${i}`}>{name}</h4>
            {answer?.isPending ? (
              <p className="quiet">{t.waiting}</p>
            ) : answer?.error ? (
              <p className="bad">{answer.error.message}</p>
            ) : !answer?.data?.can_ask ? (
              <p className="quiet">{t.cannot}</p>
            ) : answer.data.lines.length === 0 ? (
              <p className="quiet">{t.nothing}</p>
            ) : (
              <dl>
                {answer.data.lines.map((line, at) => (
                  <div key={at}>
                    <dt>{line.name}</dt>
                    <dd>{line.value}</dd>
                  </div>
                ))}
              </dl>
            )}
          </section>
        );
      })}
    </div>
  );
}
