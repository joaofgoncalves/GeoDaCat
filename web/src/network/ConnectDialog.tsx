import { Copy } from "lucide-react";
import { useState } from "react";
import { en } from "../i18n/en";
import { copyText } from "../ui/copy";
import { Dialog } from "../ui/Dialog";

const t = en.connect;

/** How QGIS and others search the catalogue themselves. */
export function ConnectDialog({ onClose }: { onClose: () => void }) {
  const [copied, setCopied] = useState(false);
  const address = `${window.location.origin}/stac`;
  const copy = async () => {
    await copyText(address);
    setCopied(true);
  };
  return (
    <Dialog title={t.title} open onClose={onClose}>
      <p>{t.text}</p>
      <ol className="steps">
        {t.steps.map((step, i) => (
          <li key={step}>
            {step}
            {i === 1 && (
              <span className="address">
                <code>{address}</code>
                <button type="button" className="plain" onClick={copy}>
                  <Copy size={14} /> {t.copy}
                </button>
              </span>
            )}
          </li>
        ))}
      </ol>
      <p className="quiet" role="status">
        {copied ? t.copied : t.other}
      </p>
    </Dialog>
  );
}
