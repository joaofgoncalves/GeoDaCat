import { en } from "../i18n/en";
import { Dialog } from "../ui/Dialog";
import { Declaration } from "./Declaration";
import { SystemCheck } from "./SystemCheck";
import { useUpdates } from "./Updates";

const t = en.about;

export function AboutDialog({ onClose }: { onClose: () => void }) {
  const updates = useUpdates().data;
  return (
    <Dialog title={t.title} open onClose={onClose}>
      <div className="about">
        <img src="/icon.svg" alt="" width={56} height={56} />
        <div>
          <p className="product">{en.app}</p>
          <p>{en.fullName}</p>
          <p className="quiet">
            {en.status.version} {updates?.version}
          </p>
          {updates?.is_newer && updates.newest && (
            <p>
              {t.newer(updates.newest)}{" "}
              {updates.page && (
                <a href={updates.page} target="_blank" rel="noreferrer">
                  {t.get}
                </a>
              )}
            </p>
          )}
        </div>
      </div>
      <h3>{t.makers.title}</h3>
      <dl className="makers">
        {t.makers.people.map(({ part, names }) => (
          <div key={part}>
            <dt>{part}</dt>
            <dd>{names}</dd>
          </div>
        ))}
      </dl>
      <Declaration />
      <h3>{en.system.title}</h3>
      <SystemCheck />
      <p className="quiet credits">{t.licence}</p>
    </Dialog>
  );
}
