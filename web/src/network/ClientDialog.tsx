import { Download, FolderOpen } from "lucide-react";
import { en } from "../i18n/en";
import { useAppState } from "../state/state";
import { Dialog } from "../ui/Dialog";
import { openWithClient, rememberClient, useAccess } from "./access";

const t = en.client;

/** On another computer, a web page cannot open Explorer. A small program does it instead. */
export function ClientDialog() {
  const [{ client }, dispatch] = useAppState();
  const { computer, has_client } = useAccess();
  if (client === null) return null;
  const close = () => dispatch({ do: "client", uid: null });
  const open = () => {
    rememberClient();
    if (client) openWithClient(client);
    close();
  };
  return (
    <Dialog title={t.title} open onClose={close}>
      <p>{t.why(computer)}</p>
      <ol className="steps">
        <li>
          {t.install}{" "}
          {has_client ? (
            <a className="button plain" href="/api/client" download>
              <Download size={15} /> {t.download}
            </a>
          ) : (
            <span className="quiet">{t.noClient}</span>
          )}
        </li>
        <li>{t.trust(computer)}</li>
      </ol>
      <p className="quiet">{t.instead}</p>
      <footer>
        <button type="button" className="plain" onClick={close}>
          {en.close}
        </button>
        <button type="button" onClick={open}>
          <FolderOpen size={15} /> {client ? t.open : t.installed}
        </button>
      </footer>
    </Dialog>
  );
}
