import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Wifi } from "lucide-react";
import { useEffect, useRef } from "react";
import { api, unwrap } from "../api/client";
import { isBusy, useSources } from "../api/queries";
import { en } from "../i18n/en";
import { useAccess } from "../network/access";
import { useWords } from "../network/system";
import { NewVersion } from "../system/NewVersion";
import { useUpdates } from "../system/Updates";

const t = en.status;

interface Props {
  onNetwork: () => void;
  onAbout: () => void;
}

export function StatusBar({ onNetwork, onAbout }: Props) {
  const { is_host, shared, computer } = useAccess();
  const words = useWords();
  const health = useQuery({
    queryKey: ["health"],
    queryFn: () => unwrap(api.GET("/api/health")),
    refetchInterval: 5000,
    retry: false,
  });
  const updates = useUpdates().data;
  const sources = useSources().data ?? [];
  const state = health.isError ? "lost" : health.data ? "connected" : "connecting";
  const client = useQueryClient();
  const wasLost = useRef(false);
  useEffect(() => {
    if (state === "connected" && wasLost.current) {
      // What failed in between would stay on the screen as if it still held.
      client.refetchQueries({ predicate: (query) => query.state.status === "error" });
    }
    if (state !== "connecting") wasLost.current = state === "lost";
  }, [state, client]);
  const sum = (key: "to_read" | "to_draw" | "assets") =>
    sources.reduce((total, source) => total + source[key], 0);
  const activity = en.sources.activity;
  const work = () => {
    if (!sources.some(isBusy)) return t.idle;
    if (sum("to_read")) return activity.reading(sum("assets") - sum("to_read"), sum("assets"));
    return sum("to_draw") ? activity.drawing(sum("to_draw")) : activity.listing;
  };
  return (
    <footer className="status-bar">
      <NewVersion server={health.data?.version} />
      <span role="status" className={`connection ${state}`}>
        {state === "lost" ? words.lost : t[state]}
      </span>
      {state === "connected" && sources.length > 0 && <span>{work()}</span>}
      <span className="spacer" />
      {is_host && shared && (
        <button type="button" className="link" onClick={onNetwork}>
          <Wifi size={13} /> {t.shared}
        </button>
      )}
      {!is_host && computer && <span>{t.guest(computer)}</span>}
      {health.data && (
        <button type="button" className="link" onClick={onAbout}>
          {updates?.is_newer && updates.newest
            ? en.about.newer(updates.newest)
            : `${t.version} ${health.data.version}`}
        </button>
      )}
    </footer>
  );
}
