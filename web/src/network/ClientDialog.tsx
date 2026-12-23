import { Download, ExternalLink, FolderOpen } from "lucide-react";
import { en } from "../i18n/en";
import { useAppState } from "../state/state";
import { Dialog } from "../ui/Dialog";
import { openWithClient, rememberClient, useAccess } from "./access";
import { systemOf } from "./systemOf";

const t = en.client;
const PAGE = "https://github.com/joaofgoncalves/GeoDaCat/releases/latest";

/** On another computer, a web page cannot open folders. A small program does it instead: the client
 * on Windows, GeoDaCat itself on Linux. */
export function ClientDialog() {
  const [{ client }, dispatch] = useAppState();
  const { computer, has_client } = useAccess();
  if (client === null) return null;
  const system = systemOf(navigator.userAgent);
  const close = () => dispatch({ do: "client", uid: null });
  const open = () => {
    rememberClient();
    if (client) openWithClient(client);
    close();
  };
  return (
    <Dialog title={t.title} open onClose={close}>
      <p>{t.why(computer)}</p>
      {system === "other" ? (
        <p>{t.nowhere}</p>
      ) : (
        <ol className="steps">
          <li>
            {system === "linux" ? t.installLinux : t.install}{" "}
            {system === "windows" && has_client ? (
              <a className="button plain" href="/api/client" download>
                <Download size={15} /> {t.download}
              </a>
            ) : (
              <a className="button plain" href={PAGE} target="_blank" rel="noreferrer">
                <ExternalLink size={15} /> {t.fromPage}
              </a>
            )}
          </li>
          <li>{t.trust(computer)}</li>
        </ol>
      )}
      <p className="quiet">{t.instead}</p>
      <footer>
        <button type="button" className="plain" onClick={close}>
          {en.close}
        </button>
        {system !== "other" && (
          <button type="button" onClick={open}>
            <FolderOpen size={15} /> {client ? t.open : t.installed}
          </button>
        )}
      </footer>
    </Dialog>
  );
}
