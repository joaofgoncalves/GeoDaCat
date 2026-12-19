import type { Cell } from "../api/client";
import { en } from "../i18n/en";

/** Numbers as they are in the file. Grouping digits would spoil codes and years. */
export function show(value: Cell): string {
  if (value === null) return en.table.noValue;
  if (typeof value === "number") return String(Number(value.toPrecision(12)));
  return String(value);
}
