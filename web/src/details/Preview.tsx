import { ChevronRight, ChevronUp } from "lucide-react";
import { useState } from "react";
import type { Details } from "../api/client";
import { previewUrl } from "../format";
import { en } from "../i18n/en";
import { useFold } from "../ui/Fold";
import { LargePreview } from "./LargePreview";

const t = en.details;

interface Props {
  dataset: Details;
  /** Of a point cloud. Empty for the usual one. */
  look: string;
  onLook: (look: string) => void;
}

export function Preview({ dataset, look, onLook }: Props) {
  const [large, setLarge] = useState(false);
  const [open, setOpen] = useFold("details.preview");
  if (dataset.preview === "ready") {
    if (!open) {
      return (
        <button type="button" className="text-button unfold" onClick={() => setOpen(true)}>
          <ChevronRight size={13} /> {t.showPreview}
        </button>
      );
    }
    return (
      <figure className="preview">
        <button
          type="button"
          className="icon-button fold"
          aria-label={t.hidePreview}
          title={t.hidePreview}
          onClick={() => setOpen(false)}
        >
          <ChevronUp size={15} />
        </button>
        <Picture
          key={`${dataset.uid} ${look}`}
          dataset={dataset}
          look={look}
          onClick={() => setLarge(true)}
        />
        {large && <LargePreview dataset={dataset} look={look} onClose={() => setLarge(false)} />}
        <Looks dataset={dataset} look={look} onLook={onLook} />
        {dataset.facts.opened === true && <figcaption>{t.opened}</figcaption>}
        {dataset.preview_partial && <figcaption>{t.partial[dataset.kind]}</figcaption>}
      </figure>
    );
  }
  if (["table", "project"].includes(dataset.kind) || dataset.placement === "empty") return null;
  return (
    <p className="preview none quiet">
      {dataset.preview === "waiting"
        ? t.drawing
        : `${t.noPreview} ${dataset.preview_problem ?? ""}`}
    </p>
  );
}

/** Another look is drawn when somebody asks for it. Until then the usual one stays, but faint. */
function Picture({ dataset, look, onClick }: Omit<Props, "onLook"> & { onClick: () => void }) {
  const [state, setState] = useState<"drawing" | "ready" | "failed">(look ? "drawing" : "ready");
  const usual = previewUrl(dataset);
  return (
    <button type="button" title={t.larger} aria-busy={state === "drawing"} onClick={onClick}>
      {state !== "ready" && <img src={usual} alt="" className="faint" />}
      {state !== "failed" && (
        <img
          src={look ? `${usual}&look=${look}` : usual}
          alt={t.preview(dataset.name)}
          className={state === "drawing" ? "waiting" : undefined}
          onLoad={() => setState("ready")}
          onError={() => look && setState("failed")}
        />
      )}
      {state !== "ready" && (
        <span className="look-note" role="status">
          {state === "drawing" ? t.lookDrawing : t.lookFailed}
        </span>
      )}
    </button>
  );
}

interface Ramp {
  from: number;
  to: number;
  colours: string[];
  at: number[];
}

function Looks({ dataset, look, onLook }: Props) {
  const looks = (dataset.facts.looks ?? []) as string[];
  const [usual] = looks;
  if (!usual) return null;
  const shown = look || usual;
  // From another side the points keep the usual colours.
  const colouring = shown === "side" || shown === "above" ? usual : shown;
  const ramp = dataset.facts.ramp as Ramp | undefined;
  return (
    <>
      <fieldset className="segments looks">
        <legend className="hidden">{t.looks.label}</legend>
        {looks.map((one) => (
          <button
            key={one}
            type="button"
            className="toggle"
            aria-pressed={one === shown}
            onClick={() => onLook(one === usual ? "" : one)}
          >
            {t.looks[one]}
          </button>
        ))}
      </fieldset>
      {colouring === "heights" && ramp && (
        <p className="height-legend">
          <span>{metres(ramp.from)}</span>
          <span
            className="height-ramp"
            style={{
              background: `linear-gradient(90deg, ${ramp.colours
                .map((colour, i) => `${colour} ${(ramp.at[i] ?? 0) * 100}%`)
                .join(", ")})`,
            }}
          />
          <span>{metres(ramp.to)}</span>
        </p>
      )}
    </>
  );
}

const metres = (value: number) =>
  `${Number(value.toFixed(Math.abs(value) < 100 ? 1 : 0)).toLocaleString("en-GB")} m`;
