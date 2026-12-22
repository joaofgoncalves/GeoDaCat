import { useMutation } from "@tanstack/react-query";
import { useState } from "react";
import { useDataset } from "../../api/queries";
import { en } from "../../i18n/en";
import { factsOf } from "../../online/facts";
import { Legend, legendUrl } from "../../online/Legend";
import { TimeChoice } from "../../online/TimeChoice";
import type { Layer, MapDocument } from "../document";
import { addLogo } from "../document";
import { uploadPicture } from "../queries";
import { Select } from "./Controls";

const t = en.composer.web;
type RasterLayer = Extract<Layer, { kind: "raster" }>;

/** A layer that a web service draws. It decides about the colours, we choose what it offers. */
export function Web({
  map,
  doc,
  layer,
  set,
  onChange,
}: {
  map: string;
  doc: MapDocument;
  layer: RasterLayer;
  set: (change: Partial<RasterLayer>) => void;
  onChange: (doc: MapDocument) => void;
}) {
  const facts = factsOf(useDataset(layer.dataset).data);
  const [hasLegend, setHasLegend] = useState(true);
  const { style, time } = layer.web ?? { style: "", time: "" };
  const put = useMutation({
    mutationFn: async () => {
      const answer = await fetch(legendUrl(layer.dataset, style));
      if (!answer.ok) throw new Error(t.noLegend);
      const picture = await answer.blob();
      const { width } = await createImageBitmap(picture);
      return { picture: await uploadPicture(map, picture), width };
    },
    onSuccess: ({ picture, width }) => onChange(addLogo(doc, picture, width)),
  });
  if (!facts) return null;
  const looks = Object.fromEntries(
    (facts.styles ?? []).map((one, i) => [
      i === 0 ? "" : one.name,
      one.title || one.name || en.webLayers.usual,
    ]),
  );
  return (
    <>
      <small>{t.drawnThere}</small>
      {Object.keys(looks).length > 1 && (
        <Select
          label={en.webLayers.look}
          value={style}
          options={looks}
          change={(next) => set({ web: { style: next, time } })}
        />
      )}
      {facts.time && (
        <div className="field">
          <span>{en.webLayers.date}</span>
          <TimeChoice
            times={facts.time}
            time={time}
            onChange={(next) => set({ web: { style, time: next } })}
          />
        </div>
      )}
      {hasLegend && (
        <div className="field">
          <span>{en.composer.elementKinds.legend}</span>
          <Legend
            key={style}
            uid={layer.dataset}
            style={style}
            name={layer.name}
            onNone={() => setHasLegend(false)}
          />
          <button
            type="button"
            className="plain"
            disabled={put.isPending}
            onClick={() => put.mutate()}
          >
            {t.putLegend}
          </button>
          {put.error && <small role="alert">{put.error.message}</small>}
        </div>
      )}
    </>
  );
}
