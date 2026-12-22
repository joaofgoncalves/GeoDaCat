import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { DatabaseBackup, RotateCcw, Trash2, TriangleAlert } from "lucide-react";
import { type FormEvent, useId, useState } from "react";
import { api, type BackupSettings, type BackupState, unwrap } from "../api/client";
import { fileSize } from "../format";
import { en, number, when } from "../i18n/en";
import { type FullSchedule, onRequest, ScheduleFields } from "../sources/ScheduleFields";
import { useAppState } from "../state/state";
import { Dialog } from "../ui/Dialog";
import { Problem } from "../ui/Problem";

const t = en.backups;
type Backup = BackupState["backups"][number];

export function BackupsDialog({ onClose }: { onClose: () => void }) {
  const client = useQueryClient();
  const [, dispatch] = useAppState();
  const [chosen, setChosen] = useState<Backup | null>(null);
  const [leaving, setLeaving] = useState<Backup | null>(null);
  const [settings, setSettings] = useState(false);
  const { data, error } = useQuery({
    queryKey: ["backups"],
    queryFn: () => unwrap(api.GET("/api/backups")),
  });
  const keep = (state: BackupState) => client.setQueryData(["backups"], state);
  const onError = (error: Error) => dispatch({ do: "notify", text: error.message, bad: true });
  const make = useMutation({
    mutationFn: () => unwrap(api.POST("/api/backups")),
    onSuccess: (state) => {
      keep(state);
      dispatch({ do: "notify", text: t.made });
    },
    onError,
  });
  const remove = useMutation({
    mutationFn: (name: string) =>
      unwrap(api.DELETE("/api/backups/{name}", { params: { path: { name } } })),
    onSuccess: keep,
    onError,
    onSettled: () => setLeaving(null),
  });
  if (chosen) {
    return <Restore backup={chosen} onBack={() => setChosen(null)} onDone={onClose} />;
  }
  if (leaving) {
    return (
      <Dialog title={t.removeTitle(when(leaving.made_at))} open onClose={() => setLeaving(null)}>
        <p>{t.removeText}</p>
        <footer>
          <button type="button" className="plain" onClick={() => setLeaving(null)}>
            {en.cancel}
          </button>
          <button
            type="button"
            className="danger"
            disabled={remove.isPending}
            onClick={() => remove.mutate(leaving.name)}
          >
            {t.removeSubmit}
          </button>
        </footer>
      </Dialog>
    );
  }
  if (settings && data) {
    return (
      <Settings
        state={data}
        onSaved={(state) => {
          keep(state);
          setSettings(false);
        }}
        onBack={() => setSettings(false)}
      />
    );
  }
  return (
    <Dialog title={t.title} open onClose={onClose}>
      <p>{t.text}</p>
      {data?.problem && (
        <p className="notice">
          <TriangleAlert size={14} /> {data.problem}
        </p>
      )}
      <p className="quiet with-link">
        {data && (data.next ? t.next(when(data.next)) : t.noNext)}
        {data && (
          <button type="button" className="text-button" onClick={() => setSettings(true)}>
            {t.change}
          </button>
        )}
      </p>
      <Problem error={error} />
      <ul className="lines backups">
        {data?.backups.map((backup) => (
          <li key={backup.folder + backup.name}>
            <span className="name">
              {when(backup.made_at)}
              <small>
                {t.reasons[backup.reason] ?? backup.reason}, {fileSize(backup.size)}
              </small>
            </span>
            <button type="button" className="plain" onClick={() => setChosen(backup)}>
              <RotateCcw size={14} /> {t.restore}
            </button>
            <button
              type="button"
              className="icon-button"
              aria-label={t.remove(when(backup.made_at))}
              title={t.remove(when(backup.made_at))}
              onClick={() => setLeaving(backup)}
            >
              <Trash2 size={14} />
            </button>
          </li>
        ))}
      </ul>
      {data?.backups.length === 0 && <p>{t.none}</p>}
      {data && <p className="path quiet">{t.folder(data.folder)}</p>}
      <footer>
        <button type="button" className="plain" onClick={onClose}>
          {en.close}
        </button>
        <button type="button" disabled={make.isPending} onClick={() => make.mutate()}>
          <DatabaseBackup size={15} /> {make.isPending ? t.making : t.make}
        </button>
      </footer>
    </Dialog>
  );
}

interface RestoreProps {
  backup: Backup;
  onBack: () => void;
  onDone: () => void;
}

/** Looks into the copy first, so that everybody can see what they would get. */
function Restore({ backup, onBack, onDone }: RestoreProps) {
  const client = useQueryClient();
  const [, dispatch] = useAppState();
  const params = { path: { name: backup.name } };
  const inside = useQuery({
    queryKey: ["backup", backup.name],
    queryFn: () => unwrap(api.GET("/api/backups/{name}", { params })),
    retry: false,
  });
  const restore = useMutation({
    mutationFn: () => unwrap(api.POST("/api/backups/{name}/restore", { params })),
    onSuccess: () => {
      dispatch({ do: "clear" });
      dispatch({ do: "select", uid: null });
      dispatch({ do: "closeTable" });
      dispatch({ do: "notify", text: t.restored });
      onDone();
    },
    onSettled: () => client.invalidateQueries(),
  });
  const problem = inside.error ?? restore.error;
  const { data } = inside;
  return (
    <Dialog title={t.restoreTitle(when(backup.made_at))} open onClose={onBack}>
      {data && (
        <p>{t.contents(data.sources, data.datasets, number(data.tags), number(data.projects))}</p>
      )}
      {!data && !problem && <p>{t.looking}</p>}
      <p>{t.restoreText}</p>
      <p className="quiet">{t.restorePromise}</p>
      {problem && (
        <p className="bad" role="alert">
          {problem.message}
        </p>
      )}
      <footer>
        <button type="button" className="plain" onClick={onBack} disabled={restore.isPending}>
          {en.repair.back}
        </button>
        <button
          type="button"
          disabled={!data || restore.isPending}
          onClick={() => restore.mutate()}
        >
          {restore.isPending ? t.restoring : t.restoreSubmit}
        </button>
      </footer>
    </Dialog>
  );
}

interface SettingsProps {
  state: BackupState;
  onSaved: (state: BackupState) => void;
  onBack: () => void;
}

function Settings({ state, onSaved, onBack }: SettingsProps) {
  const id = useId();
  const [draft, setDraft] = useState<BackupSettings>(state.settings);
  const save = useMutation({
    mutationFn: (body: BackupSettings) => unwrap(api.PUT("/api/backups/settings", { body })),
    onSuccess: onSaved,
  });
  const schedule: FullSchedule = { ...onRequest, ...draft.schedule };
  const submit = (event: FormEvent) => {
    event.preventDefault();
    save.mutate(draft);
  };
  return (
    <Dialog title={t.settings} open onClose={onBack}>
      <form onSubmit={submit}>
        <ScheduleFields
          label={t.schedule}
          hints={[t.manualHint, t.scheduleHint]}
          schedule={schedule}
          onChange={(next) => setDraft({ ...draft, schedule: next })}
        />
        <div className="field narrow">
          <label htmlFor={`${id}-keep`}>{t.keep}</label>
          <input
            id={`${id}-keep`}
            type="number"
            min={1}
            max={100}
            required
            value={draft.keep ?? ""}
            onChange={(event) => setDraft({ ...draft, keep: event.target.valueAsNumber })}
          />
          <small>{t.keepHint}</small>
        </div>
        <div className="field">
          <label htmlFor={`${id}-folder`}>{t.where}</label>
          <input
            id={`${id}-folder`}
            value={draft.folder ?? ""}
            placeholder={t.ownFolder}
            spellCheck={false}
            onChange={(event) => setDraft({ ...draft, folder: event.target.value })}
          />
          <small>{t.whereHint}</small>
        </div>
        {save.error && (
          <p className="bad" role="alert">
            {save.error.message}
          </p>
        )}
        <footer>
          <button type="button" className="plain" onClick={onBack}>
            {en.cancel}
          </button>
          <button type="submit" disabled={save.isPending}>
            {en.options.save}
          </button>
        </footer>
      </form>
    </Dialog>
  );
}
