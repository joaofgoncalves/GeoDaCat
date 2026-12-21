import type { Anchor, MapDocument } from "../document";
import type { PageLayout } from "../queries";

type Rect = { id: string; x: number; y: number; width: number; height: number };
type Range = [number, number];

function snap(start: number, length: number, others: Range[], limit: number) {
  const middle = start + length / 2;
  const targets: number[] = [];
  for (const [a, b] of others) {
    targets.push(
      a - start,
      b - start,
      a - start - length,
      b - start - length,
      (a + b) / 2 - middle,
    );
    for (const [c, d] of others) {
      if (c <= b) continue;
      const gap = c - b;
      targets.push(a - gap - length - start, d + gap - start, (b + c) / 2 - middle);
    }
  }
  const best = targets.reduce((best, n) => (Math.abs(n) < Math.abs(best) ? n : best), limit);
  return best === limit ? 0 : best;
}

function anchored(page: MapDocument["page"], part: Rect) {
  const { margin, width, height } = page;
  const { x, y, width: w, height: h } = part;
  const across = [x - margin, x + (w - width) / 2, width - margin - w - x];
  const down = [y - margin, y + (h - height) / 2, height - margin - h - y];
  const nearest = (values: number[]) =>
    values.reduce((a, b) => (Math.abs(a) <= Math.abs(b) ? a : b));
  const dx = nearest(across),
    dy = nearest(down);
  const hSide = ["left", "", "right"][across.indexOf(dx)];
  const vSide = ["top", "", "bottom"][down.indexOf(dy)];
  const anchor = ([vSide, hSide].filter(Boolean).join("-") || "middle") as Anchor;
  return { anchor, dx, dy };
}

/** Translate a selection together. Keyboard nudges bypass snapping. */
export function arrange(
  doc: MapDocument,
  layout: PageLayout,
  ids: string[],
  right: number,
  down: number,
  tolerance = 0,
  resize = false,
) {
  const parts = [...layout.frames, ...layout.elements];
  const moving = parts.filter(
    (p) =>
      ids.includes(p.id) &&
      ![...doc.frames, ...doc.elements].some((e) => e.id === p.id && e.locked),
  );
  if (!moving.length) return doc;
  const { width, height, margin } = doc.page;
  const left = Math.min(...moving.map((p) => p.x)),
    top = Math.min(...moving.map((p) => p.y));
  const w = Math.max(...moving.map((p) => p.x + p.width)) - left,
    h = Math.max(...moving.map((p) => p.y + p.height)) - top;
  if (tolerance) {
    const peers = parts.filter((p) => !moving.includes(p));
    const xs: Range[] = peers.map((p) => [p.x, p.x + p.width]),
      ys: Range[] = peers.map((p) => [p.y, p.y + p.height]);
    xs.push([margin, width - margin]);
    ys.push([margin, height - margin]);
    right += snap(left + right + (resize ? w : 0), resize ? 0 : w, xs, tolerance);
    down += snap(top + down + (resize ? h : 0), resize ? 0 : h, ys, tolerance);
  }
  const result = structuredClone(doc);
  for (const item of [...result.elements, ...result.frames]) {
    const p = moving.find((p) => p.id === item.id);
    if (!p) continue;
    const next = { ...p };
    if (resize) {
      next.width = Math.max(1, Math.min(width - p.x, p.width + right));
      next.height = Math.max(1, Math.min(height - p.y, p.height + down));
      item.box.width = next.width;
      item.box.height = next.height;
    } else {
      next.x = Math.max(0, Math.min(width - p.width, p.x + right));
      next.y = Math.max(0, Math.min(height - p.height, p.y + down));
    }
    Object.assign(item.box, anchored(doc.page, next));
  }
  return result;
}
