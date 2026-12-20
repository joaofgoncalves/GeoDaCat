import { useMutation } from "@tanstack/react-query";
import { FileUp } from "lucide-react";
import { useRef } from "react";
import { explain } from "../api/client";
import { en } from "../i18n/en";
import { useAppState } from "../state/state";

const t = en.map;
type Found = { points: [number, number][]; exact: boolean; shapes: number };

/** Takes the search area from a file, such as the outline of a study area. */
export function AreaFile() {
  const [, dispatch] = useAppState();
  const input = useRef<HTMLInputElement>(null);
  const read = useMutation({
    mutationFn: async (file: File) => {
      const address = `/api/areas?name=${encodeURIComponent(file.name)}`;
      const answer = await fetch(address, { method: "POST", body: file });
      const found = await answer.json().catch(() => null);
      if (!answer.ok) throw new Error(explain(found));
      return { found: found as Found, name: file.name.replace(/\.[^.]+$/, "") };
    },
    onSuccess: ({ found, name }) => {
      dispatch({ do: "area", area: { type: "polygon", points: found.points }, name });
      if (!found.exact) dispatch({ do: "notify", text: t.inexact(found.shapes) });
    },
    onError: (error) => dispatch({ do: "notify", text: error.message, bad: true }),
  });
  return (
    <>
      <button
        type="button"
        className="icon-button"
        title={`${t.file}: ${t.fileHint}`}
        aria-label={t.file}
        disabled={read.isPending}
        onClick={() => input.current?.click()}
      >
        <FileUp size={15} />
      </button>
      <input
        ref={input}
        type="file"
        hidden
        accept=".geojson,.json,.kml,.kmz,.gpx,.gpkg,.fgb,.zip,.gml"
        onChange={(event) => {
          const [file] = event.target.files ?? [];
          if (file) read.mutate(file);
          event.target.value = ""; // so that the same file can be chosen again
        }}
      />
    </>
  );
}
