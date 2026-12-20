import { useId } from "react";
import type { Schedule } from "../api/client";
import { en } from "../i18n/en";

const t = en.schedule;
const CHOICES = ["manual", "start", "hours", "day", "week"] as const;

export type FullSchedule = Required<Schedule>;

export const onRequest: FullSchedule = { every: "manual", hours: 6, at: "03:00", weekday: 0 };

interface Props {
  label?: string;
  /** What to say about "only when I ask", and about the others. */
  hints?: [string, string];
  schedule: FullSchedule;
  onChange: (schedule: FullSchedule) => void;
}

export function ScheduleFields({
  label = t.label,
  hints = [t.manualHint, t.hint],
  schedule,
  onChange,
}: Props) {
  const id = useId();
  const { every } = schedule;
  return (
    <div className="field">
      <label htmlFor={`${id}-every`}>{label}</label>
      <div className="joined schedule">
        <select
          id={`${id}-every`}
          value={every}
          aria-describedby={`${id}-hint`}
          onChange={(event) =>
            onChange({ ...schedule, every: event.target.value as FullSchedule["every"] })
          }
        >
          {CHOICES.map((choice) => (
            <option key={choice} value={choice}>
              {t.every[choice]}
            </option>
          ))}
        </select>
        {every === "hours" && (
          <>
            <input
              type="number"
              min={1}
              max={168}
              required
              aria-label={t.hours}
              value={Number.isNaN(schedule.hours) ? "" : schedule.hours}
              onChange={(event) => onChange({ ...schedule, hours: event.target.valueAsNumber })}
            />
            <span className="quiet">{t.hours}</span>
          </>
        )}
        {every === "week" && (
          <select
            aria-label={t.weekday}
            value={schedule.weekday}
            onChange={(event) => onChange({ ...schedule, weekday: Number(event.target.value) })}
          >
            {t.weekdays.map((name, number) => (
              <option key={name} value={number}>
                {name}
              </option>
            ))}
          </select>
        )}
        {(every === "day" || every === "week") && (
          <input
            type="time"
            required
            aria-label={t.at}
            value={schedule.at}
            onChange={(event) => onChange({ ...schedule, at: event.target.value })}
          />
        )}
      </div>
      <small id={`${id}-hint`}>{hints[every === "manual" ? 0 : 1]}</small>
    </div>
  );
}
