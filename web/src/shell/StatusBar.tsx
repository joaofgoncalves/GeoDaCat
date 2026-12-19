import { useQuery } from "@tanstack/react-query";
import { api, unwrap } from "../api/client";
import { en } from "../i18n/en";

export function StatusBar() {
  const health = useQuery({
    queryKey: ["health"],
    queryFn: () => unwrap(api.GET("/api/health")),
    refetchInterval: 5000,
    retry: false,
  });
  const state = health.isError ? "lost" : health.data ? "connected" : "connecting";
  return (
    <footer className="status-bar">
      <span role="status" className={`connection ${state}`}>
        {en.status[state]}
      </span>
      {health.data && (
        <span>
          {en.status.version} {health.data.version}
        </span>
      )}
    </footer>
  );
}
