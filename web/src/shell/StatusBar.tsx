import { useQuery } from "@tanstack/react-query";
import { api, unwrap } from "../api/client";
import { isBusy, useSources } from "../api/queries";
import { en } from "../i18n/en";

const t = en.status;

export function StatusBar() {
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
      {health.data && (
        <span>
          {t.version} {health.data.version}
        </span>
      )}
    </footer>
  );
}
