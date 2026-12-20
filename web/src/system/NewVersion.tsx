import { useEffect } from "react";
import { en } from "../i18n/en";

const t = en.newVersion;
const TRIED = "geodacat.reloaded-for";

/** After an update, an open window still holds the page of the version before. */
export function NewVersion({ server }: { server: string | undefined }) {
  const isOld = server !== undefined && server !== __VERSION__;
  const reload = () => {
    if (server) sessionStorage.setItem(TRIED, server);
    window.location.reload();
  };
  const tried = sessionStorage.getItem(TRIED) === server;
  useEffect(() => {
    // Nobody is looking, so nothing is interrupted. Once only, in case it does not help.
    const quietly = () => {
      if (isOld && !tried && document.hidden) reload();
    };
    quietly();
    document.addEventListener("visibilitychange", quietly);
    return () => document.removeEventListener("visibilitychange", quietly);
  });
  if (!isOld || tried) return null;
  return (
    <div className="new-version" role="status">
      {t.text(server)}
      <button type="button" onClick={reload}>
        {t.reload}
      </button>
    </div>
  );
}
