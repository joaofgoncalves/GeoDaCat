import { ChevronDown, ChevronUp, X } from "lucide-react";
import { type CSSProperties, useEffect, useId, useState } from "react";
import type { ImageView, Statistics, Values } from "../api/client";
import { useResultsIn } from "../api/queries";
import { sceneName } from "../format";
import { en } from "../i18n/en";
import { type Picked, useAppState } from "../state/state";
import { rangesOf, type Stretch, type Style, shortNumber, styleOf } from "./image";

const t = en.image;
type Channel = Statistics["channels"][number];
const CHANNEL_COLOURS = ["#c2362b", "#2f8a3c", "#2f66cf"];

interface Props {
  image: Picked;
  view: ImageView | undefined;
  statistics: Statistics | undefined;
  problem: string | null;
  style: Style | null;
  opacity: number;
  zoom: number;
  probe: { values: Values | undefined; loading: boolean } | null;
  onStyle: (style: Style) => void;
  onOpacity: (opacity: number) => void;
  onClose: () => void;
}

/** How the image on the map is shown, and what its numbers say. */
export function ImagePanel(props: Props) {
  const { image, view, statistics, problem, style, zoom, probe } = props;
  const [open, setOpen] = useState(true);
  return (
    <section className="image-panel" aria-label={t.label}>
      <header>
        <strong title={image.name}>{image.name}</strong>
        <button
          type="button"
          className="icon-button"
          aria-label={open ? t.fold : t.unfold}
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
          onClick={props.onClose}
        >
          <X size={14} />
        </button>
      </header>
      {open && (
        <div className="image-settings">
          {problem ? (
            <p className="bad" role="alert">
              {problem}
            </p>
          ) : !view || !style ? (
            <p className="quiet" role="status">
              {t.loading}
            </p>
          ) : (
            <>
              {zoom < view.min_zoom && <p className="quiet">{t.zoomIn}</p>}
              <Looks view={view} style={style} onStyle={props.onStyle} />
              {statistics && <Numbers {...props} view={view} style={style} found={statistics} />}
              <label className="line">
                {t.opacity}
                <input
                  type="range"
                  min={0}
                  max={1}
                  step={0.05}
                  value={props.opacity}
                  onChange={(event) => props.onOpacity(event.target.valueAsNumber)}
                />
              </label>
              <Compare image={image} />
              {probe ? <Probe view={view} {...probe} /> : <p className="quiet">{t.probe}</p>}
            </>
          )}
        </div>
      )}
    </section>
  );
}

const bandLabel = (band: ImageView["bands"][number]) =>
  [band.name ?? `${t.band} ${band.number}`, band.meaning && en.details.bandNames[band.meaning]]
    .filter(Boolean)
    .join(", ");

function Looks({
  view,
  style,
  onStyle,
}: Pick<Props, "onStyle"> & { view: ImageView; style: Style }) {
  const id = useId();
  const many = view.bands.length;
  const choose = (look: string) => {
    const known = view.looks.find((one) => one.id === look);
    if (known) onStyle(styleOf(known));
    else {
      const bands = look === "custom" ? [0, 1, 2].map((i) => style.bands[i] ?? i + 1) : [1];
      const ramp = look === "single" ? "values" : style.ramp;
      onStyle({ look, bands, index: false, ramp, mode: "plain", ranges: [] });
    }
  };
  const setBand = (at: number, band: number) =>
    onStyle({ ...style, bands: style.bands.map((b, i) => (i === at ? band : b)), ranges: [] });
  return (
    <>
      <div className="line">
        <label htmlFor={`${id}-look`}>{t.look}</label>
        <select
          id={`${id}-look`}
          value={style.look}
          onChange={(event) => choose(event.target.value)}
        >
          {view.looks.map((look) => (
            <option key={look.id} value={look.id}>
              {t.looks[look.id]}
            </option>
          ))}
          {many >= 3 && <option value="custom">{t.custom}</option>}
          {many > 1 && <option value="single">{t.single}</option>}
        </select>
      </div>
      {(style.look === "custom" || style.look === "single") &&
        style.bands.map((band, i) => (
          <div key={i} className="line">
            <label htmlFor={`${id}-band-${i}`}>
              {style.look === "custom" ? t.channels[i] : t.band}
            </label>
            <select
              id={`${id}-band-${i}`}
              value={band}
              onChange={(event) => setBand(i, Number(event.target.value))}
            >
              {view.bands.map((one) => (
                <option key={one.number} value={one.number}>
                  {bandLabel(one)}
                </option>
              ))}
            </select>
          </div>
        ))}
    </>
  );
}

interface NumbersProps extends Pick<Props, "onStyle"> {
  view: ImageView;
  style: Style;
  found: Statistics;
}

function Numbers({ view, style, found, onStyle }: NumbersProps) {
  const id = useId();
  const [stretch, setStretch] = useState<Stretch>("each");
  const usual = view.looks.find(({ id }) => id === style.look)?.range;
  // New bands start with the range that suits them.
  useEffect(() => {
    if (style.mode !== "classes" && style.ranges.length === 0) {
      onStyle({ ...style, ranges: rangesOf(found, stretch, usual) });
    }
  }, [style, found, stretch, usual, onStyle]);
  if (style.mode === "classes") return <Legend classes={found.classes} />;
  const [only] = found.channels;
  const isSingle = found.channels.length === 1;
  return (
    <>
      <Histogram channels={found.channels} ranges={style.ranges} />
      {isSingle && only ? (
        <>
          <div className="ramp" style={rampOf(view, style.ramp)} />
          <div className="ends">
            {[0, 1].map((end) => (
              <RangeInput
                key={`${end}-${style.ranges[0]?.[end]}`}
                label={end === 0 ? t.from : t.to}
                value={style.ranges[0]?.[end] ?? 0}
                onChange={(value) => {
                  const [low, high] = style.ranges[0] ?? [0, 1];
                  onStyle({ ...style, ranges: [end === 0 ? [value, high] : [low, value]] });
                }}
              />
            ))}
          </div>
          <div className="line">
            <label htmlFor={`${id}-ramp`}>{t.ramp}</label>
            <select
              id={`${id}-ramp`}
              value={style.ramp}
              onChange={(event) => onStyle({ ...style, ramp: event.target.value as Style["ramp"] })}
            >
              {Object.keys(view.ramps).map((name) => (
                <option key={name} value={name}>
                  {t.ramps[name] ?? name}
                </option>
              ))}
            </select>
          </div>
          <p className="quiet" title={t.estimated}>
            {t.numbers(shortNumber(only.mean), shortNumber(only.deviation))}
            <br />
            {t.range(shortNumber(only.min), shortNumber(only.max))}
          </p>
        </>
      ) : (
        <div className="line">
          <label htmlFor={`${id}-stretch`}>{t.stretch}</label>
          <select
            id={`${id}-stretch`}
            value={stretch}
            onChange={(event) => {
              const next = event.target.value as Stretch;
              setStretch(next);
              onStyle({ ...style, ranges: rangesOf(found, next) });
            }}
          >
            {(["each", "same", "full"] as const).map((one) => (
              <option key={one} value={one}>
                {t.stretches[one]}
              </option>
            ))}
          </select>
        </div>
      )}
    </>
  );
}

function rampOf(view: ImageView, name: string): CSSProperties {
  const stops = (view.ramps[name] ?? []) as [number, number[]][];
  const colours = stops.map(([at, rgb]) => `rgb(${rgb.join(" ")}) ${at * 100}%`);
  return { background: `linear-gradient(to right, ${colours.join(", ")})` };
}

interface RangeInputProps {
  label: string;
  value: number;
  onChange: (value: number) => void;
}

function RangeInput({ label, value, onChange }: RangeInputProps) {
  const take = (text: string) => {
    const typed = Number(text.replace(",", "."));
    if (text.trim() && Number.isFinite(typed) && typed !== value) onChange(typed);
  };
  return (
    <label>
      {label}
      <input
        inputMode="decimal"
        defaultValue={Number(value.toPrecision(4))}
        onBlur={(event) => take(event.target.value)}
        onKeyDown={(event) => event.key === "Enter" && event.currentTarget.blur()}
      />
    </label>
  );
}

const WIDE = 240;
const HIGH = 52;

function Histogram({ channels, ranges }: { channels: Channel[]; ranges: Style["ranges"] }) {
  const first = Math.min(...channels.map((c) => c.first));
  const last = Math.max(...channels.map((c) => c.last));
  const highest = Math.max(1, ...channels.flatMap((c) => c.counts));
  const across = (value: number) => ((value - first) / (last - first || 1)) * WIDE;
  return (
    <figure className="histogram">
      <svg viewBox={`0 0 ${WIDE} ${HIGH}`} role="img" aria-label={t.histogram}>
        {channels.map((channel, at) => {
          const width = (channel.last - channel.first) / channel.counts.length;
          const points = channel.counts.map(
            (count, i) =>
              `${across(channel.first + (i + 0.5) * width).toFixed(1)},${(
                HIGH - (count / highest) * (HIGH - 3)
              ).toFixed(1)}`,
          );
          const colour = channels.length === 3 ? CHANNEL_COLOURS[at] : "var(--accent)";
          const [low, high] = ranges[at] ?? [channel.first, channel.last];
          return (
            <g key={at} stroke={colour} fill={colour}>
              <path
                d={`M${across(channel.first)},${HIGH} L${points.join(" L")} L${across(channel.last)},${HIGH} Z`}
                fillOpacity={0.14}
                strokeWidth={1.2}
              />
              {[low, high].map((value, i) => (
                <line
                  key={i}
                  x1={across(value)}
                  x2={across(value)}
                  y1={0}
                  y2={HIGH}
                  strokeDasharray="2 2"
                />
              ))}
            </g>
          );
        })}
      </svg>
      <figcaption>
        <span>{shortNumber(first)}</span>
        <span>{shortNumber(last)}</span>
      </figcaption>
    </figure>
  );
}

function Legend({ classes }: { classes: Statistics["classes"] }) {
  return (
    <ul className="legend">
      {classes.map(({ value, name, colour, share }) => (
        <li key={value}>
          <i style={{ background: `rgb(${colour.join(" ")})` }} />
          <span className="name">{name ?? value}</span>
          <span className="count">{share < 0.01 ? "<1%" : `${Math.round(share * 100)}%`}</span>
        </li>
      ))}
    </ul>
  );
}

/** Other rasters that lie at the same place, oldest first. */
function Compare({ image }: { image: Picked }) {
  const [{ compare }, dispatch] = useAppState();
  const id = useId();
  const { data } = useResultsIn(
    {
      area: { type: "dataset", uid: image.uid },
      choices: { kind: ["raster"], position: ["located"] },
    },
    "acquired",
  );
  const others = data?.items ?? [];
  return (
    <div className="line">
      <label htmlFor={id}>{t.compare}</label>
      <select
        id={id}
        value={compare?.uid ?? ""}
        disabled={others.length === 0}
        title={others.length === 0 ? t.noOthers : undefined}
        onChange={(event) => {
          const other = others.find(({ uid }) => uid === event.target.value);
          dispatch({
            do: "compare",
            compare: other ? { uid: other.uid, name: sceneName(other) } : null,
          });
        }}
      >
        <option value="">{t.nothing}</option>
        {others.map((other) => (
          <option key={other.uid} value={other.uid}>
            {sceneName(other)}
          </option>
        ))}
      </select>
    </div>
  );
}

function Probe({ view, values, loading }: { view: ImageView; values?: Values; loading: boolean }) {
  if (!values) return <p className="quiet">{loading ? t.loading : t.outside}</p>;
  if (!values.inside) return <p className="quiet">{t.outside}</p>;
  const rows = view.bands.map((band, i) => ({ band, found: values.bands?.[i] }));
  return (
    <section className="probe" aria-label={t.here} aria-live="polite">
      <h3>{t.here}</h3>
      <Spectrum rows={rows} />
      <dl>
        {rows.slice(0, 30).map(({ band, found }) => (
          <div key={band.number}>
            <dt>{bandLabel(band)}</dt>
            <dd>
              {found?.value == null
                ? t.empty
                : `${shortNumber(found.value)}${band.unit && band.unit !== "reflectance" ? ` ${band.unit}` : ""}`}
            </dd>
          </div>
        ))}
      </dl>
      <p className="quiet">{t.pixel(values.column ?? 0, values.row ?? 0)}</p>
    </section>
  );
}

interface SpectrumRow {
  band: ImageView["bands"][number];
  found: { value: number | null } | undefined;
}

/** Plants, water, soil and burnt land each have a curve of their own. */
function Spectrum({ rows }: { rows: SpectrumRow[] }) {
  const points = rows
    .filter(({ band, found }) => band.wavelength && band.wavelength < 3 && found?.value != null)
    .map(({ band, found }) => ({ at: band.wavelength ?? 0, value: found?.value ?? 0 }))
    .sort((a, b) => a.at - b.at);
  if (points.length < 4) return null;
  const top = Math.max(0.4, ...points.map(({ value }) => value));
  const x = (at: number) => 6 + ((at - 0.4) / 1.9) * (WIDE - 12);
  const y = (value: number) => HIGH + 8 - (Math.max(0, value) / top) * HIGH;
  return (
    <figure className="histogram">
      <svg viewBox={`0 0 ${WIDE} ${HIGH + 12}`} role="img" aria-label={t.spectrum}>
        <polyline
          points={points.map((p) => `${x(p.at).toFixed(1)},${y(p.value).toFixed(1)}`).join(" ")}
          fill="none"
          stroke="var(--accent)"
          strokeWidth={1.5}
        />
        {points.map((p) => (
          <circle key={p.at} cx={x(p.at)} cy={y(p.value)} r={2.2} fill="var(--accent)" />
        ))}
      </svg>
      <figcaption>
        <span>0.4 µm</span>
        <span>2.3 µm</span>
      </figcaption>
    </figure>
  );
}
