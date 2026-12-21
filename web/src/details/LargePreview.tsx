import { useState } from "react";
import type { Details } from "../api/client";
import { previewUrl } from "../format";
import { en } from "../i18n/en";
import { Dialog } from "../ui/Dialog";

const t = en.details;

/** The small preview appears at once; the large one replaces it when it is drawn. */
export function LargePreview({
  dataset,
  look = "",
  onClose,
}: {
  dataset: Details;
  look?: string;
  onClose: () => void;
}) {
  const [state, setState] = useState<"drawing" | "ready" | "failed">("drawing");
  const small = previewUrl(dataset) + (look && `&look=${look}`);
  return (
    <Dialog title={dataset.name} open onClose={onClose} full>
      <div className="large-preview" aria-busy={state === "drawing"}>
        {state !== "ready" && <img src={small} alt="" className="stand-in" />}
        {state !== "failed" && (
          <img
            src={`${small}&large=true`}
            alt={t.preview(dataset.name)}
            className={state === "ready" ? undefined : "waiting"}
            onLoad={() => setState("ready")}
            onError={() => setState("failed")}
          />
        )}
        {state !== "ready" && (
          <p className="map-note" role="status">
            {state === "drawing" ? t.drawingLarger : t.noLarger}
          </p>
        )}
      </div>
    </Dialog>
  );
}
