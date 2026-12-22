import { ChevronLeft, ChevronRight } from "lucide-react";
import { type KeyboardEvent, useEffect, useRef, useState } from "react";
import { en } from "../i18n/en";
import { firstDay, later, laterMonth, today, weeksOf } from "./dates";

const t = en.calendar;
const OLDEST = 1850;

export interface CalendarProps {
  value: string | null;
  /** The month to begin with when there is no value. */
  start?: string | null;
  min?: string;
  max?: string;
  /** Days of the month on the screen that have data. */
  useMarked?: (month: string) => ReadonlySet<string> | undefined;
  onPick: (day: string) => void;
  /** For a month or a year as a whole. */
  onWhole?: (span: string) => void;
}

const none = () => undefined;

/** One month, to pick a day from. Arrow keys walk through the days, Page Up and Down through the
 * months. */
export function Calendar(props: CalendarProps) {
  const { value, start, min = "", max = "9999", useMarked = none, onPick, onWhole } = props;
  const [at, setAt] = useState(() => firstDay(value ?? start ?? today()));
  const [moved, setMoved] = useState(true); // the first day takes the focus when it opens
  const body = useRef<HTMLTableSectionElement>(null);
  const month = at.slice(0, 7);
  const year = Number(at.slice(0, 4));
  const marked = useMarked(month);
  const now = today();
  const isOut = (day: string) => day < min.slice(0, 10) || day > `${max.slice(0, 10)}~`;
  useEffect(() => {
    if (moved) body.current?.querySelector<HTMLElement>(`[data-day="${at}"]`)?.focus();
  }, [at, moved]);
  const show = (day: string, focus = false) => {
    setMoved(focus);
    setAt(day);
  };
  const walk = (event: KeyboardEvent) => {
    const weekday = (new Date(`${at}T00:00Z`).getUTCDay() + 6) % 7;
    const steps: Record<string, () => string> = {
      ArrowLeft: () => later(at, -1),
      ArrowRight: () => later(at, 1),
      ArrowUp: () => later(at, -7),
      ArrowDown: () => later(at, 7),
      Home: () => later(at, -weekday),
      End: () => later(at, 6 - weekday),
      PageUp: () => laterMonth(at, event.shiftKey ? -12 : -1),
      PageDown: () => laterMonth(at, event.shiftKey ? 12 : 1),
    };
    const next = steps[event.key]?.();
    if (!next) return;
    event.preventDefault();
    show(next, true);
  };
  const first = Math.min(OLDEST, year, Number((min || String(OLDEST)).slice(0, 4)));
  const last = Math.max(Number(now.slice(0, 4)) + 1, year);
  const years = Array.from({ length: last - first + 1 }, (_, i) => last - i);
  return (
    <div className="calendar">
      <div className="calendar-head">
        <button
          type="button"
          className="icon-button"
          aria-label={t.earlier}
          title={t.earlier}
          onClick={() => show(laterMonth(at, -1))}
        >
          <ChevronLeft size={15} />
        </button>
        <select
          value={at.slice(5, 7)}
          aria-label={t.month}
          onChange={(event) => show(`${at.slice(0, 4)}-${event.target.value}-01`)}
        >
          {t.months.map((name, i) => (
            <option key={name} value={String(i + 1).padStart(2, "0")}>
              {name}
            </option>
          ))}
        </select>
        <select
          value={year}
          aria-label={t.year}
          onChange={(event) => show(`${event.target.value}-${at.slice(5, 7)}-01`)}
        >
          {years.map((one) => (
            <option key={one}>{one}</option>
          ))}
        </select>
        <button
          type="button"
          className="icon-button"
          aria-label={t.later}
          title={t.later}
          onClick={() => show(laterMonth(at, 1))}
        >
          <ChevronRight size={15} />
        </button>
      </div>
      {/* biome-ignore lint/a11y/noNoninteractiveElementToInteractiveRole: the pattern for calendars */}
      <table role="grid" aria-label={`${t.months[Number(month.slice(5)) - 1]} ${year}`}>
        <thead>
          <tr>
            {t.weekdays.map(({ short, name }) => (
              <th key={name} scope="col" abbr={name}>
                {short}
              </th>
            ))}
          </tr>
        </thead>
        <tbody ref={body} onKeyDown={walk}>
          {weeksOf(month).map((week, i) => (
            <tr key={week.find(Boolean) ?? i}>
              {week.map((day, weekday) => {
                if (!day) return <td key={t.weekdays[weekday]?.name} />;
                const has = marked?.has(day) ?? false;
                return (
                  // biome-ignore lint/a11y/noNoninteractiveElementToInteractiveRole: as above
                  // biome-ignore lint/a11y/useFocusableInteractive: its button takes the focus
                  <td key={day} role="gridcell" aria-selected={day === value}>
                    <button
                      type="button"
                      data-day={day}
                      className={`${day === now ? "today" : ""}${has ? " has" : ""}`}
                      tabIndex={day === at ? 0 : -1}
                      disabled={isOut(day)}
                      aria-label={t.day(day, t.weekdays[weekday]?.name ?? "", has)}
                      aria-current={day === now ? "date" : undefined}
                      onClick={() => onPick(day)}
                    >
                      {Number(day.slice(8))}
                    </button>
                  </td>
                );
              })}
            </tr>
          ))}
        </tbody>
      </table>
      <div className="calendar-foot">
        {onWhole && (
          <>
            <button type="button" className="text-button" onClick={() => onWhole(month)}>
              {t.wholeMonth}
            </button>
            <button type="button" className="text-button" onClick={() => onWhole(at.slice(0, 4))}>
              {t.wholeYear}
            </button>
          </>
        )}
        <button
          type="button"
          className="text-button today"
          disabled={isOut(now)}
          onClick={() => onPick(now)}
        >
          {t.today}
        </button>
      </div>
    </div>
  );
}
