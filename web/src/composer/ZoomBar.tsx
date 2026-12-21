import { Crosshair, Minus, Plus } from "lucide-react";
import { useState } from "react";
import { en } from "../i18n/en";
import {
  changeFrame,
  groupedScale,
  type MapDocument,
  type MapFrame,
  SCALES,
  zoomed,
} from "./document";
import { useFit } from "./queries";

const t = en.composer;

/** Zoom of the map under the page, always at hand. Works on the chosen map, or on the first. */
export function ZoomBar({
  doc,
  frame,
  onChange,
}: {
  doc: MapDocument;
  frame: MapFrame;
  onChange: (doc: MapDocument) => void;
}) {
  const fit = useFit();
  const [problem, setProblem] = useState<string | null>(null);
  const set = (change: Partial<MapFrame>) => {
    setProblem(null);
    onChange(changeFrame(doc, frame.id, change));
  };
  const isRound = SCALES.includes(frame.scale);
  return (
    <div className="zoom-bar" role="toolbar" aria-label={t.zoomBar}>
      <button
        type="button"
        className="icon-button"
        disabled={frame.lock_scale}
        aria-label={t.farther}
        title={t.farther}
        onClick={() => set({ scale: zoomed(frame.scale, false) })}
      >
        <Minus size={15} />
      </button>
      <select
        aria-label={t.mapScale}
        disabled={frame.lock_scale}
        value={frame.scale}
        onChange={(event) => set({ scale: Number(event.target.value) })}
      >
        {!isRound && <option value={frame.scale}>1 : {groupedScale(frame.scale)}</option>}
        {SCALES.map((scale) => (
          <option key={scale} value={scale}>
            1 : {groupedScale(scale)}
          </option>
        ))}
      </select>
      <button
        type="button"
        className="icon-button"
        disabled={frame.lock_scale}
        aria-label={t.closer}
        title={t.closer}
        onClick={() => set({ scale: zoomed(frame.scale, true) })}
      >
        <Plus size={15} />
      </button>
      <button
        type="button"
        className="plain"
        disabled={frame.lock_centre || frame.lock_scale || fit.isPending || doc.layers.length === 0}
        onClick={() =>
          fit.mutate(
            { document: doc, frame: frame.id },
            {
              onSuccess: (found) =>
                set({ centre: found.centre as [number, number], scale: found.scale }),
              onError: (error) => setProblem(error.message),
            },
          )
        }
      >
        <Crosshair size={14} /> {t.fit}
      </button>
      {problem && (
        <span className="bad" role="alert">
          {problem}
        </span>
      )}
    </div>
  );
}
