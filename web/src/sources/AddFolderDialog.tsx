import { CornerLeftUp, Folder, HardDrive } from "lucide-react";
import { type FormEvent, useId, useState } from "react";
import { useAddSource, useBrowse } from "../api/queries";
import { en } from "../i18n/en";
import { Dialog } from "../ui/Dialog";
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
  const id = useId();
  const [path, setPath] = useState("");
  const [shown, setShown] = useState("");
  const [draft, setDraft] = useState(emptyDraft);
  const [schedule, setSchedule] = useState(onRequest);
  const [listOnly, setListOnly] = useState<boolean | null>(null); // null: the server decides
  const places = useBrowse(shown, true);
  const add = useAddSource();

  const open = (next: string) => {
    setShown(next);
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
  const problem = add.error ?? places.error;
  const cloud = places.data?.cloud;

  return (
    <form onSubmit={submit}>
      <div className="field">
        <label htmlFor={`${id}-path`}>{t.path}</label>
        <input
          id={`${id}-path`}
          value={path}
          placeholder={t.example}
          spellCheck={false}
          autoComplete="off"
          // biome-ignore lint/a11y/noAutofocus: the dialog was opened to fill in this field
          autoFocus
          onChange={(e) => {
            setPath(e.target.value);
            add.reset();
          }}
        />
      </div>
      <div className="picker">
        <div className="picker-head">
          <button
            type="button"
            className="icon-button"
            aria-label={t.up}
            title={t.up}
            disabled={places.data?.parent == null}
            onClick={() => open(places.data?.parent ?? "")}
          >
            <CornerLeftUp size={15} />
          </button>
          <span>{places.data?.path || t.places}</span>
        </div>
        <ul>
          {places.data?.folders.map((place) => (
            <li key={place.path}>
              <button type="button" onClick={() => open(place.path)}>
                {places.data.path ? <Folder size={15} /> : <HardDrive size={15} />}
                {place.name}
              </button>
            </li>
          ))}
          {places.data?.folders.length === 0 && <li className="quiet">{t.none}</li>}
        </ul>
      </div>
      {cloud && <p className="hint-box">{en.listOnly.cloud(cloud)}</p>}
      <ScheduleFields schedule={schedule} onChange={setSchedule} />
      <details>
        <summary>{en.options.show}</summary>
        <OptionsFields draft={draft} onChange={setDraft} />
        <ListOnly checked={listOnly ?? Boolean(cloud)} onChange={setListOnly} />
      </details>
      <p className="quiet">{t.note}</p>
      {problem && (
        <p className="bad" role="alert">
          {problem.message}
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
