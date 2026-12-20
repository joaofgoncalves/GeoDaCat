import { useQuery } from "@tanstack/react-query";
import { TriangleAlert } from "lucide-react";
import type { ReactNode } from "react";
import { api, type Kind, unwrap } from "../api/client";
import { labelOf } from "../filters/labels";
import { yearBars } from "../filters/Years";
import { fileSize } from "../format";
import { en, number } from "../i18n/en";
import { type Facet, queryOf, useAppState } from "../state/state";
import { KindIcon } from "../ui/KindIcon";

const t = en.overview;
const FEW = 7;

interface Line {
  key: string;
  label: string;
  icon?: ReactNode;
  count: number;
  size: number;
  onPick: () => void;
  chosen?: boolean;
}

/** What the results are made of, how much room they take, and what deserves a look. */
export function Overview() {
  const [state, dispatch] = useAppState();
  const query = queryOf(state);
  const { data, error } = useQuery({
    queryKey: ["search", "overview", query],
    queryFn: () => unwrap(api.POST("/api/search/overview", { body: { query } })),
    placeholderData: (before) => before,
  });
  if (error) return <p className="bad pad">{error.message}</p>;
  if (!data) return <div className="overview" />;
  const group = (facet: Facet): Line[] =>
    (data.groups[facet] ?? []).map(({ value, count, size }) => ({
      key: value,
      label: labelOf(facet, value),
      icon: facet === "kind" ? <KindIcon kind={value as Kind} size={14} /> : undefined,
      count,
      size,
      chosen: state.choices[facet]?.includes(value),
      onPick: () => dispatch({ do: "toggle", facet, value }),
    }));
  const years = data.years;
  const range = years.length > 0 ? `${years[0]?.value} – ${years.at(-1)?.value}` : "–";
  const hints = data.hints.filter((hint) => hint.count > 0);
  return (
    // biome-ignore lint/a11y/noNoninteractiveTabindex: the overview scrolls, also by keyboard
    <section className="overview" aria-label={t.title} tabIndex={0}>
      <dl className="tiles">
        <Tile name={t.datasets} value={number(data.datasets)} />
        <Tile name={t.files} value={number(data.files)} />
        <Tile name={t.size} value={fileSize(data.size)} />
        <Tile name={t.years} value={range} />
      </dl>
      {hints.length > 0 && (
        <div className="chart-card wide">
          <h3>{en.filters.names.hint}</h3>
          <ul className="hints">
            {hints.map((hint) => (
              <li key={hint.value}>
                <TriangleAlert size={15} />
                <span>
                  <strong>{en.filters.hints[hint.value as keyof typeof en.filters.hints]}</strong>
                  <small>
                    {t.hints[hint.value]}
                    {hint.value === "copies" &&
                      data.spare > 0 &&
                      ` ${t.spare(fileSize(data.spare))}`}
                  </small>
                </span>
                <button
                  type="button"
                  className="plain"
                  onClick={() => {
                    dispatch({ do: "choose", facet: "hint", values: [hint.value] });
                    dispatch({ do: "view", view: "table" });
                  }}
                >
                  {t.show(hint.count)}
                </button>
              </li>
            ))}
          </ul>
        </div>
      )}
      <Bars title={t.kinds} lines={group("kind")} />
      <Bars
        title={t.sources}
        bySize
        lines={data.sources.map(({ id, name, count, size }) => ({
          key: String(id),
          label: name,
          count,
          size,
          onPick: () => dispatch({ do: "go", place: { source: id, folder: null, trail: [name] } }),
        }))}
      />
      <YearChart years={years} />
      <Bars title={en.filters.names.theme} lines={group("theme")} />
      <Bars title={en.filters.names.format} lines={group("format")} />
      <Bars
        title={en.filters.names.mission}
        lines={group("mission").filter((line) => line.key !== "")}
      />
      <Bars title={en.filters.names.crs} lines={group("crs")} />
      <Bars title={en.filters.names.resolution} lines={group("resolution")} />
    </section>
  );
}

function Tile({ name, value }: { name: string; value: string }) {
  return (
    <div>
      <dt>{name}</dt>
      <dd>{value}</dd>
    </div>
  );
}

interface BarsProps {
  title: string;
  lines: Line[];
  /** The length of a bar is the room on disk instead of the number of datasets. */
  bySize?: boolean;
}

function Bars({ title, lines, bySize }: BarsProps) {
  // One value alone, or none at all, is no news.
  if (lines.filter((line) => line.key !== "").length === 0) return null;
  const measure = (line: Line) => (bySize ? line.size : line.count);
  const sorted = bySize ? [...lines].sort((a, b) => b.size - a.size) : lines;
  const shown = sorted.slice(0, FEW);
  const rest = sorted.slice(FEW);
  const largest = Math.max(1, ...sorted.map(measure));
  return (
    <div className="chart-card">
      <h3>
        {title} <small>{bySize ? t.bySize : t.byCount}</small>
      </h3>
      <ul className="bars">
        {shown.map((line) => (
          <li key={line.key}>
            <button
              type="button"
              aria-pressed={line.chosen}
              title={t.detail(line.label, line.count, fileSize(line.size))}
              onClick={line.onPick}
            >
              <span className={line.key === "" ? "name quiet" : "name"}>
                {line.icon} {line.label}
              </span>
              <span className="track">
                <span style={{ inlineSize: `${(measure(line) / largest) * 100}%` }} />
              </span>
              <span className="count">{bySize ? fileSize(line.size) : number(line.count)}</span>
            </button>
          </li>
        ))}
      </ul>
      {rest.length > 0 && (
        <p className="quiet">
          {t.rest(
            rest.length,
            bySize
              ? fileSize(rest.reduce((sum, line) => sum + line.size, 0))
              : number(rest.reduce((sum, line) => sum + line.count, 0)),
          )}
        </p>
      )}
    </div>
  );
}

function YearChart({ years }: { years: { value: string; count: number }[] }) {
  const [, dispatch] = useAppState();
  if (years.length < 2) return null;
  const bars = yearBars(years);
  const highest = Math.max(1, ...bars.map((bar) => bar.count));
  return (
    <div className="chart-card">
      <h3>
        {t.byYear} <small>{t.byCount}</small>
      </h3>
      <div className="columns-chart">
        <span className="axis">{number(highest)}</span>
        <div className="bars-area">
          {bars.map((bar) => {
            const label = bar.from === bar.to ? `${bar.from}` : `${bar.from} to ${bar.to}`;
            return (
              <button
                key={bar.from}
                type="button"
                aria-label={`${label}: ${number(bar.count)}`}
                data-tip={`${label}: ${number(bar.count)}`}
                onClick={() => dispatch({ do: "years", years: [bar.from, bar.to] })}
              >
                <span style={{ blockSize: `${(bar.count / highest) * 100}%` }} />
              </button>
            );
          })}
        </div>
        <span />
        <p className="ends-of-axis">
          <span>{bars[0]?.from}</span>
          <span>{bars.at(-1)?.to}</span>
        </p>
      </div>
    </div>
  );
}
