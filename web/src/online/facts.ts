import type { Details } from "../api/client";
import type { Times } from "./times";

/** What the catalogue knows about a layer of a web service. */
export interface ServiceFacts {
  kind: ServiceKind;
  title?: string;
  layer: string;
  credit?: string;
  credit_url?: string;
  terms?: string;
  about?: string;
  styles?: { name: string; title: string }[];
  time?: Times;
  from_scale?: number;
  to_scale?: number;
  queryable?: boolean;
  from_zoom?: number;
  to_zoom?: number;
}

export type ServiceKind = "wms" | "wmts" | "wfs" | "features" | "stac" | "tiles" | "arcgis";
const PICTURES: ReadonlySet<ServiceKind> = new Set(["wms", "wmts", "tiles", "arcgis"]);

/** Whether a service draws its layers itself, instead of handing over shapes. */
export const isPictures = (kind: ServiceKind) => PICTURES.has(kind);

export const factsOf = (dataset: Details | undefined): ServiceFacts | null =>
  (dataset?.facts.service as ServiceFacts | undefined) ?? null;
