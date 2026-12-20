import { ChevronsLeftRight } from "lucide-react";
import { Map as MapLibre, type StyleSpecification } from "maplibre-gl";
import { type KeyboardEvent, type PointerEvent, useEffect, useRef, useState } from "react";
import type { ImageView } from "../api/client";
import { en } from "../i18n/en";
import { showTiles } from "./ImageOnMap";
import { OURS } from "./layers";

interface Props {
  map: MapLibre;
  view: ImageView;
  tiles: string;
  names: [string, string];
}

/** The background of the map without what GeoDaCat drew on it. */
function background(map: MapLibre): StyleSpecification {
  const { sources, layers, ...rest } = map.getStyle();
  return {
    ...rest,
    sources: Object.fromEntries(Object.entries(sources).filter(([name]) => !OURS.has(name))),
    layers: layers.filter((layer) => !("source" in layer && OURS.has(layer.source))),
  };
}

/** A second map over the right part of the first, which follows every move of it. */
export function Swipe({ map, view, tiles, names }: Props) {
  const box = useRef<HTMLDivElement>(null);
  const frame = useRef<HTMLDivElement>(null);
  const second = useRef<MapLibre | null>(null);
  const [at, setAt] = useState(0.5);
  const wanted = useRef({ view, tiles });
  wanted.current = { view, tiles };

  useEffect(() => {
    if (!box.current) return;
    const made = new MapLibre({
      container: box.current,
      style: background(map),
      center: map.getCenter(),
      zoom: map.getZoom(),
      interactive: false,
      attributionControl: false,
    });
    second.current = made;
    const follow = () => made.jumpTo({ center: map.getCenter(), zoom: map.getZoom() });
    const resize = () => {
      made.resize();
      follow();
    };
    made.on("load", () => showTiles(made, wanted.current.view, wanted.current.tiles));
    map.on("move", follow);
    map.on("resize", resize);
    return () => {
      map.off("move", follow);
      map.off("resize", resize);
      second.current = null;
      made.remove();
    };
  }, [map]);

  useEffect(() => {
    if (second.current?.isStyleLoaded()) showTiles(second.current, view, tiles);
  }, [view, tiles]);

  const move = (event: PointerEvent) => {
    if (!event.currentTarget.hasPointerCapture(event.pointerId) || !frame.current) return;
    const { left, width } = frame.current.getBoundingClientRect();
    setAt(Math.min(0.98, Math.max(0.02, (event.clientX - left) / width)));
  };
  const key = (event: KeyboardEvent) => {
    const step = { ArrowLeft: -0.05, ArrowRight: 0.05 }[event.key];
    if (!step) return;
    event.preventDefault();
    setAt(Math.min(0.98, Math.max(0.02, at + step)));
  };
  const percent = Math.round(at * 100);
  return (
    <div className="swipe" ref={frame}>
      <div className="swipe-map" ref={box} style={{ clipPath: `inset(0 0 0 ${at * 100}%)` }} />
      <span className="swipe-name left" style={{ right: `${100 - at * 100}%` }}>
        {names[0]}
      </span>
      <span className="swipe-name right" style={{ left: `${at * 100}%` }}>
        {names[1]}
      </span>
      <div
        className="swipe-line"
        style={{ left: `${at * 100}%` }}
        role="slider"
        tabIndex={0}
        aria-label={en.image.divider}
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={percent}
        onPointerDown={(event) => event.currentTarget.setPointerCapture(event.pointerId)}
        onPointerMove={move}
        onKeyDown={key}
      >
        <i>
          <ChevronsLeftRight size={14} />
        </i>
      </div>
    </div>
  );
}
