import { CircleQuestionMark, Cloud, FileCheck, FileWarning, FileX } from "lucide-react";
import type { Details } from "../api/client";
import { en } from "../i18n/en";
import { useAppState } from "../state/state";

const t = en.details.project;

interface Layer {
  name: string;
  path: string | null;
  inside: string | null;
  where: string | null;
  status: keyof typeof t.status;
  uid: string | null;
}

const ICONS = {
  known: FileCheck,
  outside: FileWarning,
  missing: FileX,
  unknown: CircleQuestionMark,
  elsewhere: Cloud,
};

/** The data that a GIS project uses, and what the catalogue knows about it. */
export function ProjectLayers({ dataset }: { dataset: Details }) {
  const [, dispatch] = useAppState();
  const layers = (dataset.facts.layers ?? []) as Layer[];
  return (
    <ul className="project-layers">
      {layers.map((layer, i) => {
        const Icon = ICONS[layer.status];
        const { uid } = layer;
        const place = layer.path ?? [layer.where, layer.inside].filter(Boolean).join(", ");
        return (
          <li key={i} className={layer.status}>
            <Icon size={15} role="img" aria-label={t.status[layer.status]} />
            <span>
              {uid ? (
                <button type="button" onClick={() => dispatch({ do: "select", uid })}>
                  {layer.name}
                </button>
              ) : (
                layer.name
              )}
              <small className="path">{place}</small>
              {layer.status !== "known" && layer.status !== "elsewhere" && (
                <small>{t.status[layer.status]}</small>
              )}
            </span>
          </li>
        );
      })}
    </ul>
  );
}

export const missingLayers = (dataset: Details) =>
  ((dataset.facts.layers ?? []) as Layer[]).filter((layer) => layer.status === "missing").length;
