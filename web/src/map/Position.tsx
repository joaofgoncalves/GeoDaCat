import type { Map as MapLibre, MapMouseEvent } from "maplibre-gl";
import { useEffect, useRef } from "react";
import { en } from "../i18n/en";
import { useAppState } from "../state/state";
import { copyText } from "../ui/copy";
import { stored } from "../ui/stored";
import { coordinates } from "./coordinates";

const t = en.map;
const inDegrees = stored("geodacat.degrees", false);

/** The coordinates under the mouse, and the scale of the map in numbers. */
export function Position({ map }: { map: MapLibre }) {
  const text = useRef<HTMLButtonElement>(null);
  const degrees = inDegrees.use();
  const [, dispatch] = useAppState();
  useEffect(() => {
    // Written past React, because the mouse moves faster than it should draw.
    const show = ({ lngLat }: MapMouseEvent) => {
      if (text.current) text.current.textContent = coordinates(lngLat.wrap(), degrees);
    };
    const copy = async ({ lngLat }: MapMouseEvent) => {
      const { lng, lat } = lngLat.wrap();
      await copyText(`${lat.toFixed(6)}, ${lng.toFixed(6)}`);
      dispatch({ do: "notify", text: t.copied });
    };
    // Without a mouse over it, the middle of the map.
    const middle = () => {
      const isOver = map.getCanvas().matches(":hover");
      if (text.current && !isOver) {
        text.current.textContent = coordinates(map.getCenter().wrap(), degrees);
      }
    };
    middle();
    map.on("moveend", middle);
    map.on("mousemove", show);
    map.on("contextmenu", copy);
    return () => {
      map.off("moveend", middle);
      map.off("mousemove", show);
      map.off("contextmenu", copy);
    };
  }, [map, degrees, dispatch]);
  return (
    <button
      type="button"
      className="position"
      ref={text}
      title={t.position}
      onClick={() => inDegrees.set(!degrees)}
    />
  );
}
