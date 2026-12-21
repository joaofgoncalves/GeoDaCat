import { useQuery } from "@tanstack/react-query";
import { FileUp } from "lucide-react";
import { useState } from "react";
import { api, unwrap } from "../../api/client";
import type { components } from "../../api/schema";
import { en } from "../../i18n/en";
import type { Layer } from "../document";

const t = en.composer;
type Data = Extract<Layer, { dataset: string }>;
export function Qgis({ layer, set }: { layer: Data; set: (patch: Partial<Layer>) => void }) {
  const [message, say] = useState("");
  const { dataset: uid, kind } = layer;
  const { data } = useQuery({
    queryKey: ["qml", uid, kind],
    queryFn: () =>
      unwrap(api.GET("/api/maps/qml/{uid}", { params: { path: { uid }, query: { kind } } })),
    retry: false,
  });
  function apply({ style, opacity, skipped }: components["schemas"]["Imported"]) {
    if ("bands" in style !== (kind === "raster")) {
      say(t.badStyle);
      return;
    }
    set({ style, opacity } as Partial<Layer>);
    say(skipped ? t.skippedRules(skipped) : t.appliedStyle);
  }
  return (
    <>
      {data && (
        <button
          type="button"
          className="plain"
          onClick={() => apply(data as components["schemas"]["Imported"])}
        >
          {t.nearbyStyle}
        </button>
      )}
      <label className="file-button">
        <FileUp size={14} /> {t.qml}
        <input
          type="file"
          className="hidden"
          accept=".qml"
          onChange={async (e) => {
            const file = e.target.files?.[0];
            e.target.value = "";
            if (!file) return;
            try {
              if (file.size > 2000000) throw Error();
              const response = await fetch("/api/maps/qml", { method: "POST", body: file });
              if (!response.ok) throw Error();
              apply(await response.json());
            } catch {
              say(t.badStyle);
            }
          }}
        />
      </label>
      <span role="status">{message}</span>
    </>
  );
}
