/** The dates that a layer of a web service offers: single ones, or periods `from/to/step`. */
export interface Times {
  default: string;
  values: string[];
}

export type Moments =
  | { kind: "list"; values: string[] } // the newest first
  | { kind: "period"; from: string; to: string; step: Step; withClock: boolean };

export interface Step {
  count: number;
  unit: "minute" | "day" | "month" | "year";
}

const DAY: Step = { count: 1, unit: "day" };

/** `P1D`, `P1M`, `PT10M`. What nobody can follow is taken for days. */
export function stepOf(text: string | undefined): Step {
  const parts = /^P(?:(\d+)Y)?(?:(\d+)M)?(?:(\d+)W)?(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?)?/.exec(
    text ?? "",
  );
  if (!parts) return DAY;
  const [years, months, weeks, days, hours, minutes] = parts.slice(1).map((n) => Number(n ?? 0));
  if (hours || minutes) return { count: (hours ?? 0) * 60 + (minutes ?? 0), unit: "minute" };
  if (days || weeks) return { count: (days ?? 0) + (weeks ?? 0) * 7, unit: "day" };
  if (months) return { count: months, unit: "month" };
  if (years) return { count: years, unit: "year" };
  return DAY;
}

const hasClock = (text: string) => /T(?!00:00(:00(\.0+)?)?Z?$)/.test(text);

export function momentsOf({ values }: Times): Moments {
  const periods = values.filter((value) => value.includes("/")).map((value) => value.split("/"));
  if (periods.length === 0) return { kind: "list", values: values.toReversed() };
  const step = stepOf(periods.at(-1)?.[2]);
  const starts = [
    ...periods.map(([from]) => from ?? ""),
    ...values.filter((v) => !v.includes("/")),
  ];
  const ends = [...periods.map(([, to]) => to ?? ""), ...values.filter((v) => !v.includes("/"))];
  const from = starts.toSorted()[0] ?? "";
  const to = ends.toSorted().at(-1) ?? "";
  return { kind: "period", from, to, step, withClock: step.unit === "minute" || hasClock(from) };
}

/** As the service wants it: with a clock only when its own dates have one. */
export function written(moment: Date, like: string): string {
  const text = moment.toISOString();
  if (/^\d{4}$/.test(like)) return text.slice(0, 4);
  if (/^\d{4}-\d{2}$/.test(like)) return text.slice(0, 7);
  return like.includes("T") ? `${text.slice(0, 19)}Z` : text.slice(0, 10);
}

/** The date before or after this one, or null at the ends. */
export function stepped(moments: Moments, now: string, by: -1 | 1): string | null {
  if (moments.kind === "list") {
    const at = moments.values.indexOf(now);
    return at < 0 ? null : (moments.values[at - by] ?? null);
  }
  const next = new Date(now);
  if (Number.isNaN(next.getTime())) return null;
  const { count, unit } = moments.step;
  if (unit === "minute") next.setUTCMinutes(next.getUTCMinutes() + by * count);
  else if (unit === "day") next.setUTCDate(next.getUTCDate() + by * count);
  else if (unit === "month") next.setUTCMonth(next.getUTCMonth() + by * count);
  else next.setUTCFullYear(next.getUTCFullYear() + by * count);
  if (next < new Date(moments.from) || next > new Date(moments.to)) return null;
  return written(next, moments.from);
}

/** For the field of the browser, and back. */
export const toField = (value: string, withClock: boolean) =>
  withClock ? value.slice(0, 16) : value.slice(0, 10);

export const fromField = (value: string, moments: Extract<Moments, { kind: "period" }>) =>
  value === "" ? "" : written(new Date(moments.withClock ? `${value}Z` : value), moments.from);

/** `2026-12-20` for people: without the clock when it says midnight. */
export const shownTime = (value: string) =>
  hasClock(value)
    ? value.replace("T", " ").replace(/(:\d\d)(:00)?(\.0+)?Z$/, "$1")
    : value.slice(0, 10);
