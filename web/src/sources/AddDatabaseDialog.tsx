import { useMutation, useQueryClient } from "@tanstack/react-query";
import { type FormEvent, useId, useState } from "react";
import { api, type Source, unwrap } from "../api/client";
import { en } from "../i18n/en";
import { useKeeperText } from "../system/program";
import { Dialog } from "../ui/Dialog";
import { noDatabase, partsOf } from "./database";
import { onRequest, ScheduleFields } from "./ScheduleFields";

const t = en.database;

/** A PostGIS database, or a new password for one. The server tries it before it keeps it. */
export function AddDatabaseDialog({ source, onClose }: { source?: Source; onClose: () => void }) {
  const id = useId();
  const client = useQueryClient();
  const [draft, setDraft] = useState(() => (source ? partsOf(source.path) : noDatabase));
  const [password, setPassword] = useState("");
  const [schedule, setSchedule] = useState({ ...onRequest, ...source?.schedule });
  const add = useMutation({
    mutationFn: () =>
      unwrap(api.POST("/api/sources/database", { body: { ...draft, password, schedule } })),
    onSuccess: () => {
      client.invalidateQueries({ queryKey: ["sources"] });
      onClose();
    },
  });
  const keeper = useKeeperText();
  const submit = (event: FormEvent) => {
    event.preventDefault();
    add.mutate();
  };
  const text = (field: "host" | "database" | "user") => (
    <div className="field">
      <label htmlFor={`${id}-${field}`}>{t[field]}</label>
      <input
        id={`${id}-${field}`}
        value={draft[field]}
        required
        readOnly={Boolean(source)}
        spellCheck={false}
        autoComplete="off"
        onChange={(event) => setDraft({ ...draft, [field]: event.target.value })}
      />
    </div>
  );
  return (
    <Dialog title={source ? t.another : t.title} open onClose={onClose}>
      <form onSubmit={submit} autoComplete="off">
        {!source && <p className="quiet">{t.text}</p>}
        <div className="two-columns">
          {text("host")}
          <div className="field">
            <label htmlFor={`${id}-port`}>{t.port}</label>
            <input
              id={`${id}-port`}
              type="number"
              min={1}
              max={65535}
              required
              readOnly={Boolean(source)}
              value={Number.isNaN(draft.port) ? "" : draft.port}
              onChange={(event) => setDraft({ ...draft, port: event.target.valueAsNumber })}
            />
          </div>
          {text("database")}
          {text("user")}
        </div>
        <div className="field">
          <label htmlFor={`${id}-password`}>{t.password}</label>
          <input
            id={`${id}-password`}
            type="password"
            value={password}
            autoComplete="new-password"
            onChange={(event) => setPassword(event.target.value)}
          />
          <small>{keeper}</small>
        </div>
        {!source && <ScheduleFields schedule={schedule} onChange={setSchedule} />}
        {add.error && (
          <p className="bad" role="alert">
            {add.error.message}
          </p>
        )}
        <footer>
          <button type="button" className="plain" onClick={onClose}>
            {en.cancel}
          </button>
          <button type="submit" disabled={add.isPending}>
            {add.isPending ? t.trying : source ? t.save : t.submit}
          </button>
        </footer>
      </form>
    </Dialog>
  );
}
