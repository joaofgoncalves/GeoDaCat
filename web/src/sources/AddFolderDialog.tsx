import { type FormEvent, useState } from "react";
import { useAddSource } from "../api/queries";
import { en } from "../i18n/en";
import { Dialog } from "../ui/Dialog";
import { FolderPicker } from "./FolderPicker";
import { emptyDraft, fromDraft, ListOnly, OptionsFields } from "./OptionsFields";
import { onRequest, ScheduleFields } from "./ScheduleFields";

const t = en.add;

export function AddFolderDialog({ open, onClose }: { open: boolean; onClose: () => void }) {
  return (
    <Dialog title={t.title} open={open} onClose={onClose}>
      <AddFolder onClose={onClose} />
    </Dialog>
  );
}

function AddFolder({ onClose }: { onClose: () => void }) {
  const [path, setPath] = useState("");
  const [draft, setDraft] = useState(emptyDraft);
  const [schedule, setSchedule] = useState(onRequest);
  const [listOnly, setListOnly] = useState<boolean | null>(null); // null: the server decides
  const [cloud, setCloud] = useState<string | null>(null);
  const add = useAddSource();

  const choose = (next: string) => {
    setPath(next);
    add.reset();
  };
  const submit = (event: FormEvent) => {
    event.preventDefault();
    add.mutate(
      { path, ...fromDraft(draft), schedule, list_only: listOnly },
      { onSuccess: onClose },
    );
  };

  return (
    <form onSubmit={submit}>
      <FolderPicker path={path} onChange={choose} onCloud={setCloud} />
      <ScheduleFields schedule={schedule} onChange={setSchedule} />
      <details>
        <summary>{en.options.show}</summary>
        <OptionsFields draft={draft} onChange={setDraft} />
        <ListOnly checked={listOnly ?? Boolean(cloud)} onChange={setListOnly} />
      </details>
      <p className="quiet">{t.note}</p>
      {add.error && (
        <p className="bad" role="alert">
          {add.error.message}
        </p>
      )}
      <footer>
        <button type="button" className="plain" onClick={onClose}>
          {en.cancel}
        </button>
        <button type="submit" disabled={!path.trim() || add.isPending}>
          {t.submit}
        </button>
      </footer>
    </form>
  );
}
