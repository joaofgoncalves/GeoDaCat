import { FolderOpen } from "lucide-react";
import { type FormEvent, useState } from "react";
import type { Dismissal, Problems, Source } from "../api/client";
import {
  useChangeSource,
  useDismiss,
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
import { Fold } from "../ui/Fold";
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

type Group = Dismissal["group"];

interface Trouble {
  /** The number of a file, or the path of a folder. */
  key: string;
  group: Group;
  path: string;
  problem: string | null;
  dismissed: boolean;
}

/** Files and folders in one form, because the window treats them alike. */
const troublesOf = (problems: Problems | undefined): Trouble[] => [
  ...(problems?.files ?? []).map((file) => ({ ...file, key: file.asset_uid, group: file.state })),
  ...(problems?.folders ?? []).map((one) => ({ ...one, key: one.path, group: "folders" as const })),
];

export function ProblemsDialog({ source, onClose }: { source: Source; onClose: () => void }) {
  const problems = useProblems(source.id, true).data;
  const retry = useRetry();
  const dismiss = useDismiss();
  const { may_change } = useAccess();
  const t = en.problems;
  const [finding, setFinding] = useState(false);
  const all = troublesOf(problems);
  const open = all.filter((one) => !one.dismissed);
  const dismissed = all.filter((one) => one.dismissed);
  const groups = (["unreadable", "missing", "cloud-only", "folders"] as const)
    .map((group) => ({ group, found: open.filter((one) => one.group === group) }))
    .filter(({ found }) => found.length > 0);
  if (finding) return <RepairDialog source={source} onClose={onClose} />;
  return (
    <Dialog title={t.title} open onClose={onClose} wide>
      <div className="problems">
        {problems && groups.length === 0 && <p>{t.none}</p>}
        {groups.map(({ group, found }) => (
          <section key={group}>
            <h3>{t[group]}</h3>
            <Troubles source={source} found={found} />
            {may_change && (
              <div className="trouble-actions">
                {group === "unreadable" && (
                  <button
                    type="button"
                    className="link"
                    disabled={retry.isPending}
                    onClick={() => retry.mutate(source.id)}
                  >
                    {t.retry}
                  </button>
                )}
                {group === "missing" && (
                  <button type="button" className="link" onClick={() => setFinding(true)}>
                    {t.find}
                  </button>
                )}
                {found.length > 1 && (
                  <button
                    type="button"
                    className="link"
                    title={t.dismissHint}
                    onClick={() => dismiss.mutate({ source: source.id, group, dismissed: true })}
                  >
                    {t.dismissAll}
                  </button>
                )}
                {group === "missing" && <ForgetMissing source={source} count={source.missing} />}
              </div>
            )}
          </section>
        ))}
        {dismissed.length > 0 && (
          <Fold
            id="problems.dismissed"
            className="section"
            open={false}
            summary={t.dismissed(dismissed.length)}
          >
            <p className="quiet">{t.dismissHint}</p>
            <Troubles source={source} found={dismissed} />
          </Fold>
        )}
      </div>
    </Dialog>
  );
}

function Troubles({ source, found }: { source: Source; found: Trouble[] }) {
  const openFolder = useOpenFolder();
  const dismiss = useDismiss();
  const { may_change } = useAccess();
  const { paths } = useListView();
  const root = usePathOf()(source);
  const shown = (inside: string) => (paths || !inside ? joined(root, inside) : inside);
  const t = en.problems;
  return (
    <ul>
      {found.map(({ key, group, path, problem, dismissed }) => (
        <li key={group + key}>
          <span>
            <span className="path">{shown(path)}</span>
            {problem && <span className="quiet">{problem}</span>}
          </span>
          <span className="trouble-buttons">
            {group !== "missing" && group !== "folders" && (
              <button
                type="button"
                className="icon-button"
                aria-label={`${t.open}: ${path}`}
                title={t.open}
                onClick={() => openFolder(key)}
              >
                <FolderOpen size={15} />
              </button>
            )}
            {may_change && (
              <button
                type="button"
                className="text-button"
                aria-label={dismissed ? t.backOne(path) : t.dismissOne(path)}
                title={dismissed ? undefined : t.dismissHint}
                onClick={() =>
                  dismiss.mutate({ source: source.id, group, one: key, dismissed: !dismissed })
                }
              >
                {dismissed ? t.back : t.dismiss}
              </button>
            )}
          </span>
        </li>
      ))}
    </ul>
  );
}
