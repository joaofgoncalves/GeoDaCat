import { useQuery } from "@tanstack/react-query";
import { Wifi } from "lucide-react";
import { api, unwrap } from "../api/client";
import { isBusy, useSources } from "../api/queries";
import { en } from "../i18n/en";
import { useAccess } from "../network/access";

const t = en.status;

export function StatusBar({ onNetwork }: { onNetwork: () => void }) {
  const { is_host, shared, computer } = useAccess();
  const health = useQuery({
    queryKey: ["health"],
    queryFn: () => unwrap(api.GET("/api/health")),
    refetchInterval: 5000,
    retry: false,
  });
  const sources = useSources().data ?? [];
  const state = health.isError ? "lost" : health.data ? "connected" : "connecting";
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
      <span role="status" className={`connection ${state}`}>
        {t[state]}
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
        <span>
          {t.version} {health.data.version}
        </span>
      )}
    </footer>
  );
}
