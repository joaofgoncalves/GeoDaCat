import { ChevronDown } from "lucide-react";
import { useMemo } from "react";
import type { Facets } from "../api/client";
import { en, number } from "../i18n/en";
import { isFiltered, useAppState } from "../state/state";
import { Fold } from "../ui/Fold";

const t = en.filters;
const MOST_BARS = 40;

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

export function Years({ counts }: { counts: NonNullable<Facets["year"]> }) {
  const [state, dispatch] = useAppState();
  const { years } = state;
  const bars = useMemo(() => yearBars(counts), [counts]);
  const [from, to] = years;
  if (counts.length === 0 || (counts.length < 2 && !isFiltered(state))) return null;
  const highest = Math.max(1, ...bars.map((bar) => bar.count));
  const isIn = (bar: { from: number; to: number }) =>
    (from === null || bar.to >= from) && (to === null || bar.from <= to);
  const pick = (bar: { from: number; to: number }, extend: boolean) => {
    const only = from === bar.from && to === bar.to;
    if (only) dispatch({ do: "years", years: [null, null] });
    else if (extend && from !== null && to !== null) {
      dispatch({ do: "years", years: [Math.min(from, bar.from), Math.max(to, bar.to)] });
    } else dispatch({ do: "years", years: [bar.from, bar.to] });
  };
  const typed = (text: string) => (/^\d{4}$/.test(text) ? Number(text) : null);
  return (
    <Fold
      id="filter.year"
      className="facet"
      summary={
        <>
          <span>{t.year}</span>
          {(from !== null || to !== null) && <span className="badge">1</span>}
          <ChevronDown size={14} />
        </>
      }
    >
      <fieldset className="year-bars" title={t.yearHint}>
        <legend className="hidden">{t.year}</legend>
        {bars.map((bar) => {
          const label = bar.from === bar.to ? `${bar.from}` : `${bar.from} to ${bar.to}`;
          return (
            <button
              key={bar.from}
              type="button"
              aria-label={`${label}: ${number(bar.count)}`}
              title={`${label}: ${number(bar.count)}`}
              aria-pressed={from !== null && isIn(bar)}
              className={isIn(bar) ? undefined : "out"}
              onClick={(event) => pick(bar, event.shiftKey)}
            >
              <span style={{ blockSize: `${(bar.count / highest) * 100}%` }} />
            </button>
          );
        })}
      </fieldset>
      <div className="year-inputs">
        <YearInput
          key={`from-${from}`}
          label={t.from}
          value={from}
          hint={bars[0]?.from}
          onChange={(text) => dispatch({ do: "years", years: [typed(text), to] })}
        />
        <YearInput
          key={`to-${to}`}
          label={t.to}
          value={to}
          hint={bars.at(-1)?.to}
          onChange={(text) => dispatch({ do: "years", years: [from, typed(text)] })}
        />
      </div>
    </Fold>
  );
}

interface InputProps {
  label: string;
  value: number | null;
  hint: number | undefined;
  onChange: (text: string) => void;
}

function YearInput({ label, value, hint, onChange }: InputProps) {
  return (
    <label>
      {label}
      <input
        inputMode="numeric"
        maxLength={4}
        defaultValue={value ?? ""}
        placeholder={hint?.toString()}
        onBlur={(event) =>
          event.target.value !== String(value ?? "") && onChange(event.target.value)
        }
        onKeyDown={(event) => event.key === "Enter" && event.currentTarget.blur()}
      />
    </label>
  );
}
