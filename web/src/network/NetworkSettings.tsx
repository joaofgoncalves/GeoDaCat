import { Copy, ShieldAlert, TriangleAlert } from "lucide-react";
import { useChangeNetwork, useNetwork, useSources, useSurroundings } from "../api/queries";
import { en } from "../i18n/en";
import { useAppState } from "../state/state";
import { copyText } from "../ui/copy";
import { useWords } from "./system";

const t = en.network;

/** Who else may use this catalogue. */
export function NetworkSettings() {
  const { data: network, error } = useNetwork();
  const change = useChangeNetwork();
  const words = useWords();
  const [, dispatch] = useAppState();
  const around = useSurroundings(network?.on ?? false).data;
  const hidden = useSources().data?.filter((source) => !source.network_path) ?? [];
  if (error) return <p className="bad">{error.message}</p>;
  if (!network) return <p className="quiet">{t.loading}</p>;
  const { on, changes_from_host_only: limited } = network;
  const copy = async (address: string, said = t.copied) => {
    await copyText(address);
    dispatch({ do: "notify", text: said });
  };
  return (
    <div className="network">
      <label className="check switch">
        <input
          type="checkbox"
          role="switch"
          aria-checked={on}
          checked={on}
          disabled={change.isPending}
          onChange={(event) => change.mutate({ on: event.target.checked })}
        />
        <span>
          <strong>{t.on}</strong>
          <small>{change.isPending ? words.networkAsking : words.networkHint}</small>
        </span>
      </label>
      <label className="check">
        <input
          type="checkbox"
          checked={limited}
          disabled={change.isPending}
          onChange={(event) => change.mutate({ changes_from_host_only: event.target.checked })}
        />
        <span>
          {t.limit}
          <small>{limited ? t.limited : t.unlimited}</small>
        </span>
      </label>
      <p className="hint-box warn">
        <ShieldAlert size={16} /> <span>{t.noLogin}</span>
      </p>
      {on && network.problem && (
        <p className="bad" role="alert">
          {network.problem}
        </p>
      )}
      {on && network.addresses.length > 0 && (
        <section>
          <h3>{t.addresses}</h3>
          <ul className="addresses">
            {network.addresses.map((address) => (
              <li key={address}>
                <code>{address}</code>
                <button
                  type="button"
                  className="icon-button"
                  aria-label={t.copy(address)}
                  title={t.copy(address)}
                  onClick={() => copy(address)}
                >
                  <Copy size={14} />
                </button>
              </li>
            ))}
          </ul>
        </section>
      )}
      {on && !network.let_in && (
        <p className="hint-box warn">
          <TriangleAlert size={16} />
          <span>
            {t.blocked}{" "}
            <button type="button" className="link" onClick={() => change.mutate({ on: true })}>
              {t.unblock}
            </button>
          </span>
        </p>
      )}
      {on && network.firewall && (
        <div className="hint-box warn">
          <TriangleAlert size={16} />
          <div>
            {t.firewall(network.firewall.name)}
            <p className="command">
              <code>{network.firewall.command}</code>
              <button
                type="button"
                className="icon-button"
                aria-label={t.copyCommand}
                title={t.copyCommand}
                onClick={() => copy(network.firewall?.command ?? "", t.commandCopied)}
              >
                <Copy size={14} />
              </button>
            </p>
          </div>
        </div>
      )}
      {on && around && around.public_networks.length > 0 && (
        <p className="hint-box warn">
          <TriangleAlert size={16} /> <span>{t.isPublic(around.public_networks.join(", "))}</span>
        </p>
      )}
      {on && hidden.length > 0 && (
        <p className="hint-box">
          <span>{t.notShared(hidden.map((source) => source.name).join(", "))}</span>
        </p>
      )}
    </div>
  );
}
