import { FolderOpen } from "lucide-react";
import { type FormEvent, useState } from "react";
import type { Source } from "../api/client";
import {
  useChangeSource,
  useForgetMissing,
  useProblems,
  useRemoveSource,
  useReveal,
  useScanSource,
} from "../api/queries";
import { en } from "../i18n/en";
import { useAppState } from "../state/state";
import { Dialog } from "../ui/Dialog";
import { fromDraft, ListOnly, OptionsFields, toDraft } from "./OptionsFields";
import { type FullSchedule, onRequest, ScheduleFields } from "./ScheduleFields";

export function OptionsDialog({ source, onClose }: { source: Source; onClose: () => void }) {
  const [name, setName] = useState(source.name);
  const [draft, setDraft] = useState(() => toDraft(source));
  const [schedule, setSchedule] = useState<FullSchedule>({ ...onRequest, ...source.schedule });
  const [listOnly, setListOnly] = useState(source.list_only);
  const change = useChangeSource();
  const submit = (event: FormEvent) => {
    event.preventDefault();
    change.mutate(
      {
        id: source.id,
        name: name.trim() || source.name,
        options: fromDraft(draft),
        schedule,
        list_only: listOnly,
      },
      { onSuccess: onClose },
    );
  };
  return (
    <Dialog title={en.options.title(source.name)} open onClose={onClose}>
      <form onSubmit={submit}>
        <p className="path">{source.path}</p>
        <div className="field">
          <label htmlFor="source-name">{en.options.name}</label>
          <input id="source-name" value={name} onChange={(e) => setName(e.target.value)} />
        </div>
        <ScheduleFields schedule={schedule} onChange={setSchedule} />
        <OptionsFields draft={draft} onChange={setDraft} />
        <ListOnly checked={listOnly} onChange={setListOnly} />
        <footer>
          <button type="button" className="plain" onClick={onClose}>
            {en.cancel}
          </button>
          <button type="submit" disabled={change.isPending}>
            {en.options.save}
          </button>
        </footer>
      </form>
    </Dialog>
  );
}

export function RemoveDialog({ source, onClose }: { source: Source; onClose: () => void }) {
  const remove = useRemoveSource();
  const [state, dispatch] = useAppState();
  const submit = () =>
    remove.mutate(source.id, {
      onSuccess: () => {
        if (state.place?.source === source.id) dispatch({ do: "go", place: null });
        dispatch({ do: "select", uid: null });
        onClose();
      },
    });
  return (
    <Dialog title={en.remove.title(source.name)} open onClose={onClose}>
      <p>{en.remove.text}</p>
      <p className="path">{source.path}</p>
      <footer>
        <button type="button" className="plain" onClick={onClose}>
          {en.cancel}
        </button>
        <button type="button" className="danger" onClick={submit} disabled={remove.isPending}>
          {en.remove.submit}
        </button>
      </footer>
    </Dialog>
  );
}

/** Asked when so many files are gone at once that a drive may be the reason. */
export function HeldDialog({ source, onClose }: { source: Source; onClose: () => void }) {
  const scan = useScanSource();
  const t = en.held;
  return (
    <Dialog title={t.title} open onClose={onClose}>
      <p>{t.text(source.held, source.name)}</p>
      <p>{t.yes}</p>
      <p>{t.no}</p>
      <footer>
        <button type="button" className="plain" onClick={onClose}>
          {t.leave}
        </button>
        <button
          type="button"
          disabled={scan.isPending}
          onClick={() => scan.mutate({ id: source.id, accept: true }, { onSuccess: onClose })}
        >
          {t.accept}
        </button>
      </footer>
    </Dialog>
  );
}

function ForgetMissing({ source, count }: { source: Source; count: number }) {
  const [asking, setAsking] = useState(false);
  const forget = useForgetMissing();
  const t = en.problems;
  if (!asking) {
    return (
      <button type="button" className="link" onClick={() => setAsking(true)}>
        {t.forget(count)}
      </button>
    );
  }
  return (
    <div className="confirm">
      <p>{t.forgetText}</p>
      <button type="button" className="plain" onClick={() => setAsking(false)}>
        {en.cancel}
      </button>
      <button
        type="button"
        className="danger"
        disabled={forget.isPending}
        onClick={() => forget.mutate(source.id)}
      >
        {t.forgetSubmit}
      </button>
    </div>
  );
}

export function ProblemsDialog({ source, onClose }: { source: Source; onClose: () => void }) {
  const problems = useProblems(source.id, true).data;
  const reveal = useReveal();
  const t = en.problems;
  const groups = (["unreadable", "missing", "cloud-only"] as const)
    .map((state) => ({ state, files: problems?.files.filter((f) => f.state === state) ?? [] }))
    .filter((group) => group.files.length > 0);
  return (
    <Dialog title={t.title} open onClose={onClose} wide>
      <div className="problems">
        {problems && groups.length === 0 && problems.folders.length === 0 && <p>{t.none}</p>}
        {groups.map((group) => (
          <section key={group.state}>
            <h3>{t[group.state]}</h3>
            <ul>
              {group.files.map((file) => (
                <li key={file.asset_uid}>
                  <span>
                    <span className="path">{file.path}</span>
                    {file.problem && <span className="quiet">{file.problem}</span>}
                  </span>
                  {file.state !== "missing" && (
                    <button
                      type="button"
                      className="icon-button"
                      aria-label={`${t.open}: ${file.path}`}
                      title={t.open}
                      onClick={() => reveal.mutate(file.asset_uid)}
                    >
                      <FolderOpen size={15} />
                    </button>
                  )}
                </li>
              ))}
            </ul>
            {group.state === "missing" && <ForgetMissing source={source} count={source.missing} />}
          </section>
        ))}
        {problems && problems.folders.length > 0 && (
          <section>
            <h3>{t.folders}</h3>
            <ul>
              {problems.folders.map((folder) => (
                <li key={folder.path}>
                  <span>
                    <span className="path">{folder.path || source.path}</span>
                    <span className="quiet">{folder.problem}</span>
                  </span>
                </li>
              ))}
            </ul>
          </section>
        )}
      </div>
    </Dialog>
  );
}
