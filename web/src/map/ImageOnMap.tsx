import type { Map as MapLibre, MapMouseEvent, RasterTileSource } from "maplibre-gl";
import { useCallback, useEffect, useState } from "react";
import type { ImageView } from "../api/client";
import { useDataset } from "../api/queries";
import { type Picked, useAppState } from "../state/state";
import { ImagePanel } from "./ImagePanel";
import { alike, rangesOf, type Style, styleOf, tilesOf } from "./image";
import { IMAGE, PREVIEW } from "./layers";
import { Swipe } from "./Swipe";
import { useStatistics, useValues, useView } from "./useImage";

interface Props {
  map: MapLibre;
  /** Counts loaded styles. Each one starts without our layers. */
  ready: number;
  image: Picked;
  onFit: (bounds: number[]) => void;
}

/** A raster in full detail, with its settings, the values under a click, and a second one. */
export function ImageOnMap({ map, ready, image, onFit }: Props) {
  const [state, dispatch] = useAppState();
  const [style, setStyle] = useState<Style | null>(null);
  const [opacity, setOpacity] = useState(1);
  const [zoom, setZoom] = useState(map.getZoom());
  const [at, setAt] = useState<{ lon: number; lat: number } | null>(null);
  const view = useView(image.uid);
  const statistics = useStatistics(image.uid, style);
  const version = useDataset(image.uid).data?.modified_at ?? "";
  const values = useValues(image.uid, at);
  const { data } = view;

  const [first] = data?.looks ?? [];
  if (first && !style) setStyle(styleOf(first));

  useEffect(() => {
    if (data) onFit(data.bounds);
  }, [data, onFit]);

  useEffect(() => {
    const zoomed = () => setZoom(map.getZoom());
    const clicked = ({ lngLat }: MapMouseEvent) => {
      const { lng, lat } = lngLat.wrap();
      setAt({ lon: lng, lat });
    };
    map.on("zoomend", zoomed);
    map.on("click", clicked);
    map.getCanvas().classList.add("probing");
    return () => {
      map.off("zoomend", zoomed);
      map.off("click", clicked);
      map.getCanvas()?.classList.remove("probing");
    };
  }, [map]);

  const tiles = style && tilesOf(image.uid, style, version);
  useEffect(() => {
    if (ready && data && tiles) showTiles(map, data, tiles);
  }, [map, ready, data, tiles]);
  useEffect(() => () => removeTiles(map), [map]);
  useEffect(() => {
    if (ready && map.getLayer(IMAGE)) map.setPaintProperty(IMAGE, "raster-opacity", opacity);
  }, [map, opacity, tiles, ready]);

  const other = useOther(state.compare, style, data);
  const close = useCallback(() => dispatch({ do: "image", image: null }), [dispatch]);
  const problem = view.error?.message ?? statistics.error?.message ?? null;
  return (
    <>
      {ready > 0 && state.compare && other && (
        <Swipe
          key={`${state.compare.uid}-${ready}`}
          map={map}
          tiles={other.tiles}
          view={other.view}
          names={[image.name, state.compare.name]}
        />
      )}
      <ImagePanel
        image={image}
        view={data}
        statistics={statistics.data}
        problem={problem}
        style={style}
        opacity={opacity}
        zoom={zoom}
        probe={at && { values: values.data, loading: values.isPending }}
        onStyle={setStyle}
        onOpacity={setOpacity}
        onClose={close}
      />
    </>
  );
}

/** The second raster, shown in the same way as the first if it can be. */
function useOther(other: Picked | null, style: Style | null, own: ImageView | undefined) {
  const view = useView(other?.uid).data;
  const version = useDataset(other?.uid ?? null).data?.modified_at ?? "";
  const same = style && own && view ? alike(style, own, view) : null;
  const [first] = view?.looks ?? [];
  const look = same ?? (first ? styleOf(first) : null);
  const statistics = useStatistics(other?.uid, look).data;
  if (!other || !view || !look || !statistics || !style || !own) return null;
  const unitOf = (one: ImageView, band: number | undefined) =>
    one.bands.find(({ number }) => number === band)?.unit;
  const unit = unitOf(own, style.bands[0]);
  // Numbers with the same meaning get the same colours. Otherwise each is shown at its best.
  const isComparable =
    same !== null && (style.index || (unit && unit === unitOf(view, look.bands[0])));
  const usual = view.looks.find(({ id }) => id === look.look)?.range;
  const ranges =
    isComparable && style.mode !== "classes" ? style.ranges : rangesOf(statistics, "each", usual);
  const tiles = tilesOf(other.uid, { ...look, ranges }, version);
  return tiles ? { view, tiles } : null;
}

export function showTiles(map: MapLibre, view: ImageView, tiles: string) {
  const known = map.getSource<RasterTileSource>(IMAGE);
  if (known) {
    known.setTiles([tiles]);
    return;
  }
  const [west = -180, south = -85, east = 180, north = 85] = view.bounds;
  map.addSource(IMAGE, {
    type: "raster",
    tiles: [tiles],
    tileSize: 256,
    minzoom: view.min_zoom,
    maxzoom: view.max_zoom,
    bounds: [west, south, east, north],
  });
  map.addLayer(
    {
      id: IMAGE,
      type: "raster",
      source: IMAGE,
      minzoom: view.min_zoom,
      // Beyond the detail of the file, its pixels are shown as they are.
      paint: { "raster-resampling": "nearest", "raster-fade-duration": 100 },
    },
    map.getLayer("area-fill") ? "area-fill" : undefined,
  );
  // The preview stands in while the map shows too much for the image itself.
  if (map.getLayer(PREVIEW)) map.setLayerZoomRange(PREVIEW, 0, view.min_zoom);
}

function removeTiles(map: MapLibre) {
  // The map itself may be gone already.
  if (!map.getCanvas()?.isConnected || !map.style) return;
  if (map.getLayer(IMAGE)) map.removeLayer(IMAGE);
  if (map.getSource(IMAGE)) map.removeSource(IMAGE);
  if (map.getLayer(PREVIEW)) map.setLayerZoomRange(PREVIEW, 0, 24);
}
