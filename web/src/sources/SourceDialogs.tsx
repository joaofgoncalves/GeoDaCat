import { FolderOpen } from "lucide-react";
import { type FormEvent, useState } from "react";
import type { Source } from "../api/client";
import {
  useChangeSource,
  useForgetMissing,
  useProblems,
  useRemoveSource,
  useRetry,
  useScanSource,
} from "../api/queries";
import { LosingMaps } from "../composer/LosingMaps";
import { en } from "../i18n/en";
import { useAccess, useOpenFolder, usePathOf } from "../network/access";
import { RepairDialog } from "../repair/RepairDialog";
import { useAppState } from "../state/state";
import { Dialog } from "../ui/Dialog";
import { joined, useListView } from "./listView";
import { fromDraft, ListOnly, OptionsFields, toDraft } from "./OptionsFields";
import { type FullSchedule, onRequest, ScheduleFields } from "./ScheduleFields";

export function OptionsDialog({ source, onClose }: { source: Source; onClose: () => void }) {
  const [name, setName] = useState(source.name);
  const [draft, setDraft] = useState(() => toDraft(source));
  const [schedule, setSchedule] = useState<FullSchedule>({ ...onRequest, ...source.schedule });
  const [listOnly, setListOnly] = useState(source.list_only);
  const [networkPath, setNetworkPath] = useState(source.own_network_path ?? "");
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
        network_path: networkPath,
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
        {!source.is_database && (
          <>
            <OptionsFields draft={draft} onChange={setDraft} />
            <ListOnly checked={listOnly} onChange={setListOnly} />
          </>
        )}
        {!source.is_database && !source.path.startsWith("\\\\") && (
          <div className="field">
            <label htmlFor="network-path">{en.options.networkPath}</label>
            <input
              id="network-path"
              value={networkPath}
              placeholder={source.network_path ?? "\\\\NAS\\GIS"}
              spellCheck={false}
              onChange={(event) => setNetworkPath(event.target.value)}
            />
            <small>
              {source.network_path && !source.own_network_path
                ? en.options.networkFound
                : en.options.networkMissing}
            </small>
          </div>
        )}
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
      <LosingMaps source={source.id} />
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
      <LosingMaps source={source.id} missing />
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
  const openFolder = useOpenFolder();
  const retry = useRetry();
  const { may_change } = useAccess();
  const { paths } = useListView();
  const root = usePathOf()(source);
  const shown = (inside: string) => (paths || !inside ? joined(root, inside) : inside);
  const t = en.problems;
  const [finding, setFinding] = useState(false);
  const groups = (["unreadable", "missing", "cloud-only"] as const)
    .map((state) => ({ state, files: problems?.files.filter((f) => f.state === state) ?? [] }))
    .filter((group) => group.files.length > 0);
  if (finding) return <RepairDialog source={source} onClose={onClose} />;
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
                    <span className="path">{shown(file.path)}</span>
                    {file.problem && <span className="quiet">{file.problem}</span>}
                  </span>
                  {file.state !== "missing" && (
                    <button
                      type="button"
                      className="icon-button"
                      aria-label={`${t.open}: ${file.path}`}
                      title={t.open}
                      onClick={() => openFolder(file.asset_uid)}
                    >
                      <FolderOpen size={15} />
                    </button>
                  )}
                </li>
              ))}
            </ul>
            {group.state === "unreadable" && may_change && (
              <button
                type="button"
                className="link"
                disabled={retry.isPending}
                onClick={() => retry.mutate(source.id)}
              >
                {t.retry}
              </button>
            )}
            {group.state === "missing" && may_change && (
              <>
                <button type="button" className="link" onClick={() => setFinding(true)}>
                  {t.find}
                </button>
                <ForgetMissing source={source} count={source.missing} />
              </>
            )}
          </section>
        ))}
        {problems && problems.folders.length > 0 && (
          <section>
            <h3>{t.folders}</h3>
            <ul>
              {problems.folders.map((folder) => (
                <li key={folder.path}>
                  <span>
                    <span className="path">{shown(folder.path)}</span>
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
