import { Grid3x3, Table2, Waypoints } from "lucide-react";
import type { Kind } from "../api/client";
import { en } from "../i18n/en";

const icons = { raster: Grid3x3, vector: Waypoints, table: Table2 };

export function KindIcon({ kind, size = 15 }: { kind: Kind; size?: number }) {
  const Icon = icons[kind];
  return (
    <Icon className={`kind kind-${kind}`} size={size} role="img" aria-label={en.kinds[kind]} />
  );
}
