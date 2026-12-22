import { useQuery } from "@tanstack/react-query";
import { type FormEvent, useEffect, useId, useRef, useState } from "react";
import { type Area, api, type Kind, type Selection, unwrap } from "../api/client";
import { useResults } from "../api/queries";
import { fileSize } from "../format";
import { en } from "../i18n/en";
import { areaLabel } from "../map/areaLabel";
import { mapView } from "../map/camera";
import { useAppState } from "../state/state";
import { Dialog } from "../ui/Dialog";

const t = en.data;
const KEY = "geodacat.data";

interface Settings {
  raster: keyof typeof t.rasters;
  vector: keyof typeof t.vectors;
}
const standard: Settings = { raster: "tif", vector: "gpkg" };

function remembered(): Settings {
  try {
    return { ...standard, ...JSON.parse(localStorage.getItem(KEY) ?? "{}") };
  } catch {
    return standard;
  }
}

interface Props {
  what: Selection;
  count: number;
  name?: string;
  /** When it is only one: offers just what fits it. */
  kind?: Kind;
  onClose: () => void;
}

/** Copies of the data itself: cut to an area, in another format or coordinate system. */
export function DataDialog({ what, count, name, kind, onClose }: Props) {
  const [order, setOrder] = useState<string | null>(null);
  const running = useRef(false);
  const close = () => {
    // A finished file stays for an hour, because the browser may still be fetching it.
    if (order && running.current) {
      api.DELETE("/api/orders/{uid}", { params: { path: { uid: order } } });
    }
    onClose();
  };
  return (
    <Dialog title={t.title(count, name)} open onClose={close}>
      {order ? (
        <Outcome
          order={order}
          onRunning={(is) => {
            running.current = is;
          }}
          onClose={close}
        />
      ) : count > t.mostNumber ? (
        <p className="bad">{t.most(t.mostNumber)}</p>
      ) : (
        <Form what={what} kind={kind} onOrder={setOrder} onClose={close} />
      )}
    </Dialog>
  );
}

function Form({
  what,
  kind,
  onOrder,
  onClose,
}: Pick<Props, "what" | "kind" | "onClose"> & { onOrder: (uid: string) => void }) {
  const id = useId();
  const [state] = useAppState();
  const [settings, setSettings] = useState(remembered);
  const [where, setWhere] = useState<keyof typeof t.areas>(state.area ? "search" : "whole");
  const [crs, setCrs] = useState("");
  const [pixel, setPixel] = useState("");
  const [problem, setProblem] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const { facets } = useResults(0, 0);
  const view = mapView();
  const hasVectors = kind === undefined || ["vector", "table", "cad"].includes(kind);
  const hasRasters = kind === undefined || kind === "raster";
  // Point clouds and models are always copied as they are, so there is nothing to choose.
  const onlyFiles =
    (!hasRasters || settings.raster === "original") &&
    (!hasVectors || settings.vector === "original");

  const clip = (): Area | null => {
    if (where === "search") return state.area;
    if (where === "whole" || !view) return null;
    const [west = 0, south = 0, east = 0, north = 0] = view;
    return { type: "box", west, south, east, north };
  };
  const submit = async (event: FormEvent) => {
    event.preventDefault();
    localStorage.setItem(KEY, JSON.stringify(settings));
    setBusy(true);
    setProblem(null);
    try {
      const size = Number(pixel.replace(",", "."));
      const wishes = { ...settings, crs: crs.trim() || null, pixel: pixel.trim() ? size : null };
      const begun = await unwrap(api.POST("/api/orders", { body: { what, wishes, clip: clip() } }));
      onOrder(begun.uid);
    } catch (error) {
      setProblem((error as Error).message);
      setBusy(false);
    }
  };
  return (
    <form onSubmit={submit}>
      <p className="quiet">{t.explain}</p>
      <div className="two-columns">
        {hasRasters && (
          <Choice
            label={t.raster}
            options={t.rasters}
            value={settings.raster}
            onChange={(raster) => setSettings({ ...settings, raster })}
          />
        )}
        {hasVectors && (
          <Choice
            label={t.vector}
            options={t.vectors}
            value={settings.vector}
            onChange={(vector) => setSettings({ ...settings, vector })}
          />
        )}
      </div>
      <fieldset className="choice" disabled={onlyFiles}>
        <legend>{t.area}</legend>
        {(Object.keys(t.areas) as (keyof typeof t.areas)[]).map((one) => (
          <label key={one}>
            <input
              type="radio"
              name="area"
              checked={where === one}
              disabled={(one === "search" && !state.area) || (one === "view" && !view)}
              onChange={() => setWhere(one)}
            />
            <span>
              {t.areas[one]}
              {one === "search" && state.area && <small>{areaLabel(state)}</small>}
            </span>
          </label>
        ))}
      </fieldset>
      <div className="two-columns">
        <div className="field">
          <label htmlFor={`${id}-crs`}>{t.crs}</label>
          <input
            id={`${id}-crs`}
            value={crs}
            placeholder={t.crsKeep}
            disabled={onlyFiles}
            list={`${id}-known`}
            pattern="\s*[A-Za-z]+:\d+\s*"
            onChange={(event) => setCrs(event.target.value)}
          />
          <datalist id={`${id}-known`}>
            {[
              ...new Set([
                "EPSG:4326",
                ...(facets?.crs ?? []).map((e) => e.value).filter((v) => v.startsWith("EPSG:")),
              ]),
            ].map((code) => (
              <option key={code} value={code} />
            ))}
          </datalist>
          <small>{t.crsHint}</small>
        </div>
        <div className="field" hidden={!hasRasters}>
          <label htmlFor={`${id}-pixel`}>{t.pixel}</label>
          <input
            id={`${id}-pixel`}
            value={pixel}
            inputMode="decimal"
            placeholder={t.crsKeep}
            pattern="\s*\d+([.,]\d+)?\s*"
            disabled={settings.raster === "original"}
            onChange={(event) => setPixel(event.target.value)}
          />
          <small>{t.pixelHint}</small>
        </div>
      </div>
      {(onlyFiles || kind === undefined) && (
        <p className="quiet">{onlyFiles ? t.untouched : t.others}</p>
      )}
      {problem && (
        <p className="bad" role="alert">
          {problem}
        </p>
      )}
      <footer>
        <button type="button" className="plain" onClick={onClose}>
          {en.cancel}
        </button>
        <button type="submit" disabled={busy}>
          {t.submit}
        </button>
      </footer>
    </form>
  );
}

interface ChoiceProps<T extends string> {
  label: string;
  options: Record<T, string>;
  value: T;
  onChange: (value: T) => void;
}

function Choice<T extends string>({ label, options, value, onChange }: ChoiceProps<T>) {
  const id = useId();
  return (
    <div className="field">
      <label htmlFor={id}>{label}</label>
      <select id={id} value={value} onChange={(event) => onChange(event.target.value as T)}>
        {(Object.entries(options) as [T, string][]).map(([one, text]) => (
          <option key={one} value={one}>
            {text}
          </option>
        ))}
      </select>
    </div>
  );
}

interface OutcomeProps {
  order: string;
  onRunning: (is: boolean) => void;
  onClose: () => void;
}

function Outcome({ order, onRunning, onClose }: OutcomeProps) {
  const { data, error } = useQuery({
    queryKey: ["order", order],
    queryFn: () => unwrap(api.GET("/api/orders/{uid}", { params: { path: { uid: order } } })),
    refetchInterval: (query) =>
      !query.state.data || query.state.data.state === "running" ? 400 : false,
    retry: false,
  });
  const isReady = data?.state === "ready";
  onRunning(!data || data.state === "running");
  const address = `/api/orders/${order}/file`;
  useEffect(() => {
    // Saved at once. The button is there for a second try.
    if (isReady) window.location.assign(address);
  }, [isReady, address]);
  const problem = error?.message ?? data?.problem;
  return (
    <div className="order">
      {data?.state === "running" && (
        <div className="progress">
          <progress max={data.total} value={data.done} aria-label={t.starting} />
          <span role="status">
            {data.name ? t.running(data.done, data.total, data.name) : t.starting}
          </span>
        </div>
      )}
      {isReady && <p className="good">{t.ready(fileSize(data.size ?? 0))}</p>}
      {problem && (
        <p className="bad" role="alert">
          {problem}
        </p>
      )}
      {isReady && data.skipped.length > 0 && <p className="quiet">{t.skipped(data.skipped)}</p>}
      {data && <Reasons title={t.incomplete} of={data.incomplete} />}
      {data && <Reasons title={t.failed} of={data.failed} />}
      <footer>
        <button type="button" className="plain" onClick={onClose}>
          {data?.state === "running" ? t.stop : en.close}
        </button>
        {isReady && (
          <a className="button" href={address}>
            {t.save}
          </a>
        )}
      </footer>
    </div>
  );
}

function Reasons({ title, of }: { title: string; of: { name: string; reason: string }[] }) {
  if (of.length === 0) return null;
  return (
    <div>
      <p>{title}</p>
      <ul className="pairs">
        {of.map((one, i) => (
          <li key={`${i} ${one.name}`}>
            <span>{one.name}</span>
            <span className="quiet">{one.reason}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}
