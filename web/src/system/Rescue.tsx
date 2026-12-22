import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { RotateCcw } from "lucide-react";
import { useState } from "react";
import { api, unwrap } from "../api/client";
import { fileSize } from "../format";
import { en, when } from "../i18n/en";

const t = en.rescue;

/** Below the message that the catalogue is damaged: the way back to a working one. */
export function Rescue() {
  const client = useQueryClient();
  const [chosen, setChosen] = useState<string | null>(null);
  const { data } = useQuery({
    queryKey: ["rescue"],
    queryFn: () => unwrap(api.GET("/api/rescue")),
    retry: false, // other computers may not ask
  });
  const begin = useMutation({
    mutationFn: (backup: string | null) => unwrap(api.POST("/api/rescue", { body: { backup } })),
    onSettled: () => client.invalidateQueries(),
  });
  if (!data?.is_damaged) return null;
  const { backups } = data;
  const wanted = chosen ?? backups[0]?.name ?? null;
  return (
    <div className="rescue">
      <p>{backups.length > 0 ? t.text : t.none}</p>
      {backups.length > 0 && (
        <select
          aria-label={t.which}
          value={wanted ?? ""}
          onChange={(event) => setChosen(event.target.value)}
        >
          {backups.map((one) => (
            <option key={one.folder + one.name} value={one.name}>
              {`${when(one.made_at)}, ${en.backups.reasons[one.reason] ?? one.reason}, ${fileSize(one.size)}`}
            </option>
          ))}
        </select>
      )}
      <footer>
        {wanted && (
          <button type="button" disabled={begin.isPending} onClick={() => begin.mutate(wanted)}>
            <RotateCcw size={14} /> {t.restore}
          </button>
        )}
        <button
          type="button"
          className="plain"
          disabled={begin.isPending}
          onClick={() => begin.mutate(null)}
        >
          {t.empty}
        </button>
      </footer>
      <p className="quiet">{t.promise}</p>
      {begin.error && (
        <p className="bad" role="alert">
          {begin.error.message}
        </p>
      )}
    </div>
  );
}
