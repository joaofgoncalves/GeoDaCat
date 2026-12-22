/** Dates as people write them, day first, and as ISO: `2005`, `2005-03` or `2005-03-14`. */

const two = (value: number) => String(value).padStart(2, "0");

const daysIn = (year: number, month: number) => new Date(Date.UTC(year, month, 0)).getUTCDate();

function joined(year: string, month?: string, day?: string): string | null {
  const [y, m, d] = [Number(year), Number(month ?? 1), Number(day ?? 1)];
  if (y < 1000 || m < 1 || m > 12 || d < 1 || d > daysIn(y, m)) return null;
  return [year, month && two(m), day && two(d)].filter(Boolean).join("-");
}

const FORMS: [RegExp, (found: string[]) => string | null][] = [
  [/^(\d{4})$/, ([y = ""]) => joined(y)],
  [/^(\d{4})[./\s-](\d\d?)$/, ([y = "", m]) => joined(y, m)],
  [/^(\d\d?)[./\s-](\d{4})$/, ([m, y = ""]) => joined(y, m)],
  [/^(\d{4})[./\s-](\d\d?)[./\s-](\d\d?)$/, ([y = "", m, d]) => joined(y, m, d)],
  [/^(\d\d?)[./\s-](\d\d?)[./\s-](\d{4})$/, ([d, m, y = ""]) => joined(y, m, d)],
];

/** What was typed, as ISO. null when it is no date, such as 31/02/2005. */
export function readDate(text: string): string | null {
  const typed = text.trim().replace(/\s*([./-])\s*/g, "$1");
  for (const [form, make] of FORMS) {
    const found = form.exec(typed);
    if (found) return make(found.slice(1));
  }
  return null;
}

/** `2005-03-14` as 14/03/2005. */
export const writeDate = (iso: string) =>
  iso
    .split("/")
    .map((end) => end.split("-").reverse().join("/"))
    .join(" to ");

export const firstDay = (iso: string) => `${iso}-01-01`.slice(0, 10);

export function lastDay(iso: string): string {
  const [year = 0, month = 12, day] = iso.split("-").map(Number);
  return `${iso.slice(0, 4)}-${two(month)}-${two(day ?? daysIn(year, month))}`;
}

export const isDay = (iso: string) => iso.length === 10;

/** Days of the month in weeks from Monday, with null where another month is. */
export function weeksOf(month: string): (string | null)[][] {
  const [year = 0, number = 1] = month.split("-").map(Number);
  const before = (new Date(`${month}-01T00:00Z`).getUTCDay() + 6) % 7;
  const days = Array.from({ length: daysIn(year, number) }, (_, i) => `${month}-${two(i + 1)}`);
  const cells = [...Array<null>(before).fill(null), ...days];
  while (cells.length % 7) cells.push(null);
  return Array.from({ length: cells.length / 7 }, (_, i) => cells.slice(i * 7, i * 7 + 7));
}

/** The day so many days later. */
export function later(day: string, days: number): string {
  const date = new Date(`${day}T00:00Z`);
  date.setUTCDate(date.getUTCDate() + days);
  return date.toISOString().slice(0, 10);
}

/** The same day so many months later, or the last one of a shorter month. */
export function laterMonth(day: string, months: number): string {
  const [year = 0, month = 1, date = 1] = day.split("-").map(Number);
  const count = year * 12 + month - 1 + months;
  const [y, m] = [Math.floor(count / 12), (count % 12) + 1];
  return `${String(y).padStart(4, "0")}-${two(m)}-${two(Math.min(date, daysIn(y, m)))}`;
}

/** Today where the user is. */
export function today(now = new Date()): string {
  return `${now.getFullYear()}-${two(now.getMonth() + 1)}-${two(now.getDate())}`;
}
