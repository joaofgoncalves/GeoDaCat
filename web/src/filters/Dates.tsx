import { ChevronDown } from "lucide-react";
import { type ReactNode, useMemo } from "react";
import type { Facets } from "../api/client";
import { useDaysWithData } from "../api/queries";
import { en, number } from "../i18n/en";
import { hasDates, queryOf, rangeOf, useAppState } from "../state/state";
import { DateField } from "../ui/DateField";
import { firstDay, lastDay } from "../ui/dates";
import { Fold } from "../ui/Fold";

const t = en.filters;
const MOST_BARS = 40;
const MOST_NAMED = 6; // years that have room below their bars

/** Groups years so that the bars stay wide enough to hit: single years, then 2, 5, 10 ... */
export function yearBars(counts: { value: string; count: number }[]) {
  const years = counts.map((entry) => ({ year: Number(entry.value), count: entry.count }));
  const first = years[0]?.year ?? 0;
  const last = years.at(-1)?.year ?? 0;
  const step = [1, 2, 5, 10, 25, 50].find((s) => (last - first) / s < MOST_BARS) ?? 100;
  const start = Math.floor(first / step) * step;
  const bars = Array.from({ length: Math.floor((last - start) / step) + 1 }, (_, i) => ({
    from: start + i * step,
    to: start + (i + 1) * step - 1,
    count: 0,
  }));
  for (const { year, count } of years) {
    const bar = bars[Math.floor((year - start) / step)];
    if (bar) bar.count += count;
  }
  return bars;
}

/** When the data are from, or when their files were changed: bars to click, and two dates. */
export function Dates({ facets }: { facets: Facets }) {
  const [state, dispatch] = useAppState();
  const counts = facets.year ?? [];
  const bars = useMemo(() => yearBars(counts), [counts]);
  const [from, to] = rangeOf(state);
  const { fileDates, rough } = state;
  const unsure = facets.rough?.[0]?.count ?? 0;
  const set = (range: [string | null, string | null]) => dispatch({ do: "range", range });
  const years = counts.map(({ value }) => value);
  const field = (which: "from" | "to") => (
    <div>
      <label htmlFor={`dates-${which}`}>{t[which]}</label>
      <DateField
        id={`dates-${which}`}
        name={t[which]}
        value={which === "from" ? from : to}
        start={(which === "from" ? to : from) ?? years.at(-1)}
        placeholder={which === "from" ? years[0] : years.at(-1)}
        useMarked={useDaysOf}
        onChange={(value) => set(which === "from" ? [value, to] : [from, value])}
        onWhole={(span) => set([span, span])}
      />
    </div>
  );
  const single = from && to && from.slice(0, 4) === to.slice(0, 4) ? from.slice(0, 4) : null;
  return (
    <Fold
      id="filter.year"
      className="facet"
      summary={
        <>
          <span>{t.year}</span>
          {hasDates(state) && <span className="badge">1</span>}
          <ChevronDown size={14} />
        </>
      }
    >
      <fieldset className="which-date">
        <legend className="hidden">{t.whichDate}</legend>
        {([false, true] as const).map((isFile) => (
          <button
            key={String(isFile)}
            type="button"
            className="toggle"
            aria-pressed={fileDates === isFile}
            title={isFile ? t.ofFileHint : t.ofDataHint}
            onClick={() => dispatch({ do: "dating", fileDates: isFile })}
          >
            {isFile ? t.ofFile : t.ofData}
          </button>
        ))}
      </fieldset>
      {counts.length === 0 ? (
        <p className="quiet">{hasDates(state) ? t.noDatesThere : t.noDates}</p>
      ) : (
        <Bars
          name={t.year}
          bars={bars.map((bar) => ({
            label: bar.from === bar.to ? `${bar.from}` : `${bar.from} to ${bar.to}`,
            below: bars.length <= MOST_NAMED ? String(bar.from) : undefined,
            count: bar.count,
            from: String(bar.from),
            to: String(bar.to),
          }))}
        />
      )}
      {bars.length > MOST_NAMED && (
        <p className="bar-ends">
          <span>{years[0]}</span>
          <span>{years.at(-1)}</span>
        </p>
      )}
      {single && <Months year={single} counts={facets.month ?? []} />}
      <div className="date-inputs">
        {field("from")}
        {field("to")}
      </div>
      {unsure > 0 && (
        <p className="date-note">
          {rough ? t.roughIn(unsure) : t.roughOut(unsure)}{" "}
          <button
            type="button"
            className="text-button"
            onClick={() => dispatch({ do: "dating", rough: !rough })}
          >
            {rough ? t.leaveOut : t.include}
          </button>
        </p>
      )}
    </Fold>
  );
}

function useDaysOf(month: string) {
  const [state] = useAppState();
  return useDaysWithData(queryOf(state), month);
}

/** The year that was chosen, month by month. */
function Months({ year, counts }: { year: string; counts: NonNullable<Facets["month"]> }) {
  const bars = t.monthNames.map((name, i) => {
    const month = `${year}-${String(i + 1).padStart(2, "0")}`;
    const count = counts.find(({ value }) => value === month)?.count ?? 0;
    return { label: `${name} ${year}`, below: name[0], count, from: month, to: month };
  });
  if (bars.every(({ count }) => count === 0)) return null;
  return <Bars name={t.month} bars={bars} />;
}

interface Bar {
  label: string;
  below?: string | undefined;
  count: number;
  /** A year or a month, as ISO. */
  from: string;
  to: string;
}

function Bars({ name, bars }: { name: string; bars: Bar[] }) {
  const [state, dispatch] = useAppState();
  const highest = Math.max(1, ...bars.map((bar) => bar.count));
  const [from, to] = rangeOf(state);
  const [start, end] = [from && firstDay(from), to && lastDay(to)];
  const isMonths = bars[0]?.from.length === 7;
  const pick = (bar: Bar, extend: boolean) => {
    const [first, last] = [firstDay(bar.from), lastDay(bar.to)];
    let range: [string | null, string | null] = [bar.from, bar.to];
    if (start === first && end === last) {
      // A second click takes it back: a month to its year, a year to all of them.
      range = isMonths ? [bar.from.slice(0, 4), bar.to.slice(0, 4)] : [null, null];
    } else if (extend && start && end) {
      range = [first < start ? bar.from : from, last > end ? bar.to : to];
    }
    dispatch({ do: "range", range });
  };
  return (
    <fieldset className={bars[0]?.below ? "year-bars named" : "year-bars"} title={t.yearHint}>
      <legend className="hidden">{name}</legend>
      {bars.map((bar): ReactNode => {
        const isIn = (!start || lastDay(bar.to) >= start) && (!end || firstDay(bar.from) <= end);
        const text = `${bar.label}: ${number(bar.count)}`;
        return (
          <button
            key={bar.from}
            type="button"
            aria-label={text}
            title={text}
            aria-pressed={(start || end) !== null && isIn}
            className={isIn ? undefined : "out"}
            onClick={(event) => pick(bar, event.shiftKey)}
          >
            <span style={{ blockSize: `${(bar.count / highest) * 100}%` }} />
            {bar.below && <small>{bar.below}</small>}
          </button>
        );
      })}
    </fieldset>
  );
}
