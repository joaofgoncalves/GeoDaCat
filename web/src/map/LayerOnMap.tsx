import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { ChevronDown, ChevronUp, X } from "lucide-react";
import type { ExpressionSpecification, GeoJSONSource, Map as MapLibre } from "maplibre-gl";
import { useCallback, useEffect, useId, useMemo, useState } from "react";
import { api, type Column, unwrap } from "../api/client";
import { useColumnSummary } from "../api/queries";
import { en, number } from "../i18n/en";
import { type Picked, useAppState } from "../state/state";
import { show } from "../table/show";
import { useDark } from "../ui/theme";
import { type Colouring, colouring, LAYER, LAYER_PARTS } from "./colouring";

const t = en.vectorLayer;

interface Props {
  map: MapLibre;
  /** Counts loaded styles. Each one starts without our layers. */
  ready: number;
  layer: Picked;
  onFit: (bounds: number[]) => void;
  bounds: number[] | null | undefined;
}

type View = { west: number; south: number; east: number; north: number; pixel: number };

function viewOf(map: MapLibre): View {
  const b = map.getBounds();
  const round = (value: number) => Number(value.toFixed(5));
  const [west, south, east, north] = [b.getWest(), b.getSouth(), b.getEast(), b.getNorth()].map(
    round,
  ) as [number, number, number, number];
  return { west, south, east, north, pixel: (east - west) / map.getCanvas().clientWidth };
}

/** The shapes of a vector layer as they are in the file, with colours by one of its fields. */
export function LayerOnMap({ map, ready, layer, onFit, bounds }: Props) {
  const [, dispatch] = useAppState();
  const isDark = useDark();
  const [view, setView] = useState<View>(() => viewOf(map));
  const [column, setColumn] = useState<number | null>(null);
  const [fid, setFid] = useState<number | null>(null);
  const [open, setOpen] = useState(true);
  const id = useId();
  const { uid } = layer;

  useEffect(() => {
    if (bounds) onFit(bounds);
  }, [bounds, onFit]);
  useEffect(() => {
    const moved = () => setView(viewOf(map));
    map.on("moveend", moved);
    map.getCanvas().classList.add("probing");
    return () => {
      map.off("moveend", moved);
      map.getCanvas()?.classList.remove("probing");
    };
  }, [map]);

  const columns = useQuery({
    queryKey: ["rows", uid, "columns"],
    queryFn: () =>
      unwrap(
        api.GET("/api/datasets/{uid}/rows", { params: { path: { uid }, query: { limit: 1 } } }),
      ),
    staleTime: 60_000,
    retry: false,
  }).data?.columns;
  const summary = useColumnSummary(uid, column ?? 0, column !== null).data;
  const chosen = column === null ? undefined : columns?.[column];
  const colours = useMemo(
    () => colouring(column === null ? undefined : summary, chosen?.kind, isDark),
    [column, summary, chosen?.kind, isDark],
  );

  const { data, error, isFetching } = useQuery({
    queryKey: ["rows", uid, "features", view, column],
    queryFn: () =>
      unwrap(
        api.GET("/api/datasets/{uid}/features", {
          params: { path: { uid }, query: { ...view, column: column ?? undefined } },
        }),
      ),
    placeholderData: keepPreviousData,
    retry: false,
  });

  useEffect(() => {
    if (!ready) return;
    addParts(map);
    return () => removeParts(map);
  }, [map, ready]);
  useEffect(() => {
    if (!ready || !data) return;
    map
      .getSource<GeoJSONSource>(LAYER)
      ?.setData(data as unknown as GeoJSON.FeatureCollection<GeoJSON.Geometry>);
  }, [map, ready, data]);
  useEffect(() => {
    if (ready) paint(map, colours.expression, fid, isDark);
  }, [map, ready, colours, fid, isDark]);

  useEffect(() => {
    const clicked = (event: { point: { x: number; y: number } }) => {
      const { x, y } = event.point;
      const around: [[number, number], [number, number]] = [
        [x - 3, y - 3],
        [x + 3, y + 3],
      ];
      const layers = LAYER_PARTS.filter((part) => map.getLayer(part));
      const [hit] = map.queryRenderedFeatures(around, { layers });
      setFid(hit ? Number(hit.properties.fid) : null);
    };
    map.on("click", clicked);
    return () => {
      map.off("click", clicked);
    };
  }, [map]);

  const close = useCallback(() => dispatch({ do: "image", image: null }), [dispatch]);
  const drawn = data?.features.length ?? 0;
  return (
    <section className="image-panel" aria-label={t.label} aria-busy={isFetching}>
      <header>
        <strong title={layer.name}>{layer.name}</strong>
        <button
          type="button"
          className="icon-button"
          aria-label={open ? en.image.fold : en.image.unfold}
          aria-expanded={open}
          onClick={() => setOpen(!open)}
        >
          {open ? <ChevronUp size={14} /> : <ChevronDown size={14} />}
        </button>
        <button
          type="button"
          className="icon-button"
          aria-label={t.close}
          title={t.close}
          onClick={close}
        >
          <X size={14} />
        </button>
      </header>
      {open && (
        <div className="image-settings">
          {error && (
            <p className="bad" role="alert">
              {error.message}
            </p>
          )}
          {columns && columns.length > 0 && (
            <div className="line">
              <label htmlFor={`${id}-colour`}>{t.colour}</label>
              <select
                id={`${id}-colour`}
                value={column ?? ""}
                onChange={(event) =>
                  setColumn(event.target.value === "" ? null : Number(event.target.value))
                }
              >
                <option value="">{t.oneColour}</option>
                {columns.map((one, i) => (
                  <option key={one.name} value={i}>
                    {one.alias ?? one.name}
                  </option>
                ))}
              </select>
            </div>
          )}
          <Key colours={colours} />
          {data && (
            <p className="quiet" role="status">
              {drawn < data.in_view || data.partial
                ? t.some(drawn, data.in_view, data.partial)
                : t.all(drawn)}
            </p>
          )}
          {fid === null ? (
            <p className="quiet">{t.click}</p>
          ) : (
            <Attributes uid={uid} fid={fid} columns={columns ?? []} />
          )}
        </div>
      )}
    </section>
  );
}

function Key({ colours }: { colours: Colouring }) {
  if (colours.ramp) {
    const { low, high, stops } = colours.ramp;
    return (
      <div>
        <div
          className="ramp"
          style={{ background: `linear-gradient(to right, ${stops.join(", ")})` }}
        />
        <p className="ends">
          <span>{show(low)}</span>
          <span>{show(high)}</span>
        </p>
      </div>
    );
  }
  if (colours.classes.length === 0) return null;
  return (
    <ul className="legend">
      {colours.classes.map(({ label, colour, count }) => (
        <li key={label}>
          <i style={{ background: colour }} />
          <span className="name">{label}</span>
          {count !== null && <span className="count">{number(count)}</span>}
        </li>
      ))}
    </ul>
  );
}

function Attributes({ uid, fid, columns }: { uid: string; fid: number; columns: Column[] }) {
  const { data, error } = useQuery({
    queryKey: ["rows", uid, "row", fid],
    queryFn: () =>
      unwrap(api.GET("/api/datasets/{uid}/rows/{fid}", { params: { path: { uid, fid } } })),
    placeholderData: keepPreviousData,
    retry: false,
  });
  if (error) return <p className="bad">{error.message}</p>;
  return (
    <section className="probe" aria-label={t.attributes} aria-live="polite">
      <h3>{t.attributes}</h3>
      <dl className="attributes">
        {(data?.columns ?? columns).map((column, i) => {
          const value = data?.cells[i];
          return (
            <div key={column.name}>
              <dt>{column.alias ?? column.name}</dt>
              <dd>{value == null ? en.table.noValue : show(value)}</dd>
            </div>
          );
        })}
      </dl>
    </section>
  );
}

// ---------- drawing ----------

const empty: GeoJSON.FeatureCollection = { type: "FeatureCollection", features: [] };

function addParts(map: MapLibre) {
  if (map.getSource(LAYER)) return;
  const below = map.getLayer("feature-fill") ? "feature-fill" : undefined;
  const of = (...types: string[]): ExpressionSpecification => [
    "in",
    ["geometry-type"],
    ["literal", types],
  ];
  map.addSource(LAYER, { type: "geojson", data: empty });
  map.addLayer(
    { id: "layer-fill", type: "fill", source: LAYER, filter: of("Polygon", "MultiPolygon") },
    below,
  );
  map.addLayer(
    {
      id: "layer-line",
      type: "line",
      source: LAYER,
      filter: of("Polygon", "MultiPolygon", "LineString", "MultiLineString"),
      layout: { "line-cap": "round", "line-join": "round" },
    },
    below,
  );
  map.addLayer(
    { id: "layer-point", type: "circle", source: LAYER, filter: of("Point", "MultiPoint") },
    below,
  );
}

function removeParts(map: MapLibre) {
  if (!map.getCanvas()?.isConnected || !map.style) return;
  for (const part of LAYER_PARTS) if (map.getLayer(part)) map.removeLayer(part);
  if (map.getSource(LAYER)) map.removeSource(LAYER);
}

function paint(
  map: MapLibre,
  colour: ExpressionSpecification | string,
  fid: number | null,
  isDark: boolean,
) {
  if (!map.getLayer("layer-fill")) return;
  const isChosen: ExpressionSpecification = ["==", ["get", "fid"], fid ?? -1];
  const strong = isDark ? "#ffffff" : "#1b2530";
  const isArea: ExpressionSpecification = [
    "in",
    ["geometry-type"],
    ["literal", ["Polygon", "MultiPolygon"]],
  ];
  map.setPaintProperty("layer-fill", "fill-color", colour);
  map.setPaintProperty("layer-fill", "fill-opacity", ["case", isChosen, 0.85, 0.55]);
  map.setPaintProperty("layer-line", "line-color", ["case", isChosen, strong, colour]);
  map.setPaintProperty("layer-line", "line-width", ["case", isChosen, 3, isArea, 0.8, 1.8]);
  map.setPaintProperty("layer-point", "circle-color", colour);
  map.setPaintProperty("layer-point", "circle-radius", ["case", isChosen, 8, 5]);
  map.setPaintProperty("layer-point", "circle-stroke-width", ["case", isChosen, 3, 1]);
  map.setPaintProperty("layer-point", "circle-stroke-color", [
    "case",
    isChosen,
    strong,
    isDark ? "#1b232b" : "#ffffff",
  ]);
}
