import type { ScanRun } from "../api/client";
import { en } from "../i18n/en";

const t = en.history;
const ORDER = ["new", "changed", "moved", "returned", "missing", "held"] as const;

/** What a scan found, in words. Unchanged files are not worth mentioning. */
export function summary(run: Pick<ScanRun, "counts" | "outcome" | "finished_at" | "unlisted">) {
  if (run.outcome === "offline") return t.offline;
  if (run.outcome === "interrupted") return t.interrupted;
  const parts = ORDER.filter((key) => run.counts[key]).map((key) => t[key](run.counts[key] ?? 0));
  if (run.outcome === null) return t.running;
  if (run.unlisted > 0) parts.push(en.sources.unlisted(run.unlisted));
  if (parts.length === 0) parts.push(t.same);
  if (run.counts.links) parts.push(t.links(run.counts.links));
  return parts.join(", ") + (run.finished_at ? "" : `. ${t.reading}`);
}
