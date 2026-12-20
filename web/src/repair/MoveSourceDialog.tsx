import { useState } from "react";
import type { Source } from "../api/client";
import { en } from "../i18n/en";
import { FolderPicker } from "../sources/FolderPicker";
import { Dialog } from "../ui/Dialog";
import { useApplyTrial, useTrial } from "./queries";

const t = en.repair.source;

/** For a whole source that lies somewhere else now: another drive letter, another NAS. */
export function MoveSourceDialog({ source, onClose }: { source: Source; onClose: () => void }) {
  const [folder, setFolder] = useState("");
  const trial = useTrial();
  const apply = useApplyTrial();
  const found = trial.data?.source;
  const look = (path: string) => {
    setFolder(path);
    trial.start({ kind: "source", source: source.id, folder: path });
  };
  if (found && trial.data) {
    const { id } = trial.data;
    const there = found.same + found.changed;
    return (
      <Dialog title={t.title(source.name)} open onClose={onClose}>
        <ul className="moves">
          <li>
            <span className="path">{source.path}</span>
            <span aria-hidden="true">→</span>
            <span className="path">{found.folder}</span>
          </li>
        </ul>
        {there > 0 ? (
          <ul className="tally">
            {found.same > 0 && <li className="good">{t.same(found.same)}</li>}
            {found.changed > 0 && <li>{t.changed(found.changed)}</li>}
            {found.lost > 0 && <li className="bad">{t.lost(found.lost)}</li>}
            {found.new > 0 && <li>{t.new(found.new)}</li>}
          </ul>
        ) : (
          <p className="bad">{t.nothing}</p>
        )}
        {found.lost > 0 && there > 0 && (
          <details>
            <summary>{t.which}</summary>
            <ul className="paths-list">
              {found.lost_examples.map((path) => (
                <li key={path} className="path">
                  {path}
                </li>
              ))}
            </ul>
          </details>
        )}
        {found.better && (
          <p className="hint-box">
            {t.better(found.better)}{" "}
            <button type="button" className="text-button" onClick={() => look(found.better ?? "")}>
              {t.useBetter}
            </button>
          </p>
        )}
        <p className="quiet">{t.promise}</p>
        <footer>
          <button type="button" className="plain" onClick={trial.forget}>
            {en.repair.back}
          </button>
          <button
            type="button"
            disabled={there === 0 || apply.isPending}
            onClick={() => apply.mutate({ id }, { onSuccess: onClose })}
          >
            {t.submit}
          </button>
        </footer>
      </Dialog>
    );
  }
  return (
    <Dialog title={t.title(source.name)} open onClose={onClose}>
      <p>{t.intro}</p>
      <p className="path quiet">{t.before(source.path)}</p>
      <FolderPicker path={folder} onChange={setFolder} label={t.where} />
      {trial.problem && (
        <p className="bad" role="alert">
          {trial.problem}
        </p>
      )}
      {trial.looking && (
        <div className="progress">
          <progress aria-label={en.repair.looking} />
          <span>{trial.seen > 0 ? en.repair.seen(trial.seen) : en.repair.looking}</span>
        </div>
      )}
      <footer>
        <button type="button" className="plain" onClick={onClose}>
          {en.cancel}
        </button>
        <button
          type="button"
          disabled={!folder.trim() || trial.looking}
          onClick={() => look(folder)}
        >
          {t.look}
        </button>
      </footer>
    </Dialog>
  );
}
