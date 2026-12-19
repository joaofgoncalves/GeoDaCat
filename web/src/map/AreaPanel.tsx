import { X } from "lucide-react";
import type { Relation } from "../api/client";
import { length } from "../format";
import { en } from "../i18n/en";
import { useAppState } from "../state/state";
import { areaLabel } from "./areaLabel";

const t = en.map;
const RADII = [1000, 2000, 5000, 10_000, 25_000, 50_000, 100_000, 250_000];
const RELATIONS: Relation[] = ["intersects", "within", "contains"];

/** Settings of the search area, shown on the map while there is one. */
export function AreaPanel() {
  const [state, dispatch] = useAppState();
  const { area, areaName, follow, relation } = state;
  if (!area || follow) return null;
  const radii =
    area.type === "circle" && !RADII.includes(area.radius)
      ? [...RADII, area.radius].sort((a, b) => a - b)
      : RADII;
  return (
    <div className="area-panel">
      <div className="area-title">
        <strong className="name">{areaLabel(state)}</strong>
        <button
          type="button"
          className="icon-button"
          aria-label={t.remove}
          title={t.remove}
          onClick={() => dispatch({ do: "area", area: null })}
        >
          <X size={14} />
        </button>
      </div>
      {area.type === "circle" && (
        <label>
          {t.radius}
          <select
            value={area.radius}
            onChange={(event) =>
              dispatch({
                do: "area",
                area: { ...area, radius: Number(event.target.value) },
                name: areaName,
              })
            }
          >
            {radii.map((radius) => (
              <option key={radius} value={radius}>
                {length(radius)}
              </option>
            ))}
          </select>
        </label>
      )}
      <label>
        {t.relation}
        <select
          value={relation}
          onChange={(event) =>
            dispatch({ do: "relation", relation: event.target.value as Relation })
          }
        >
          {RELATIONS.map((value) => (
            <option key={value} value={value}>
              {t.relations[value]}
            </option>
          ))}
        </select>
      </label>
    </div>
  );
}
