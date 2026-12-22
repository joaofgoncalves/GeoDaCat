import { ChevronLeft, ChevronRight } from "lucide-react";
import { en } from "../i18n/en";
import { fromField, momentsOf, shownTime, stepped, type Times, toField } from "./times";

const t = en.webLayers;

/** A date that a layer offers, with the one before and the one after beside it. */
export function TimeChoice({
  times,
  time,
  onChange,
}: {
  times: Times;
  time: string;
  onChange: (time: string) => void;
}) {
  const moments = momentsOf(times);
  const now = time || times.default;
  const go = (by: -1 | 1) => {
    const next = stepped(moments, now, by);
    if (next) onChange(next);
  };
  const { kind } = moments;
  return (
    <div className="time-choice">
      <button
        type="button"
        className="icon-button"
        aria-label={t.earlier}
        title={t.earlier}
        disabled={!stepped(moments, now, -1)}
        onClick={() => go(-1)}
      >
        <ChevronLeft size={14} />
      </button>
      {kind === "list" ? (
        <select value={now} aria-label={t.date} onChange={(event) => onChange(event.target.value)}>
          {!moments.values.includes(now) && <option value={now}>{shownTime(now)}</option>}
          {moments.values.map((value) => (
            <option key={value} value={value}>
              {shownTime(value)}
            </option>
          ))}
        </select>
      ) : (
        <input
          type={moments.withClock ? "datetime-local" : "date"}
          aria-label={t.date}
          value={toField(now, moments.withClock)}
          min={toField(moments.from, moments.withClock)}
          max={toField(moments.to, moments.withClock)}
          onChange={(event) => {
            const next = fromField(event.target.value, moments);
            if (next) onChange(next);
          }}
        />
      )}
      <button
        type="button"
        className="icon-button"
        aria-label={t.later}
        title={t.later}
        disabled={!stepped(moments, now, 1)}
        onClick={() => go(1)}
      >
        <ChevronRight size={14} />
      </button>
    </div>
  );
}
