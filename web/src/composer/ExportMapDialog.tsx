import { type FormEvent, useId, useState } from "react";
import { fileSize } from "../format";
import { en } from "../i18n/en";
import { Dialog } from "../ui/Dialog";
import { useOnline } from "./Basemap";
import { cancelExport, useExport, useStartExport, type Wishes } from "./queries";

const t = en.composer.exporting;
const RESOLUTIONS = { pdf: [150, 300], png: [96, 150, 300, 600] } as const;

/** Writes the saved map into a file, in the background, and offers it when it is ready. */
export function ExportMapDialog({
  uid,
  name,
  onClose,
}: {
  uid: string;
  name: string;
  onClose: () => void;
}) {
  const id = useId();
  const online = useOnline();
  const [wishes, setWishes] = useState<Required<Wishes>>({
    format: "pdf",
    dpi: 300,
    online,
    transparent: false,
    title: "",
    author: "",
  });
  const start = useStartExport();
  const [running, setRunning] = useState<string | null>(null);
  const progress = useExport(running).data;
  const change = (part: Partial<Wishes>) => setWishes({ ...wishes, ...part });
  const submit = (event: FormEvent) => {
    event.preventDefault();
    start.mutate({ map: uid, wishes }, { onSuccess: (state) => setRunning(state.uid) });
  };
  const close = () => {
    if (running && progress?.state === "running") void cancelExport(running);
    onClose();
  };
  return (
    <Dialog title={t.title(name)} open onClose={close}>
      <form onSubmit={submit}>
        <fieldset className="choices">
          <legend>{t.format}</legend>
          {(["pdf", "png"] as const).map((format) => (
            <label key={format} className="check">
              <input
                type="radio"
                name={`${id}-format`}
                checked={wishes.format === format}
                onChange={() => change({ format, dpi: format === "pdf" ? 300 : 300 })}
              />
              <strong>{t.formats[format].name}</strong>
              <span className="quiet">{t.formats[format].use}</span>
            </label>
          ))}
        </fieldset>
        <div className="field">
          <label htmlFor={`${id}-dpi`}>{wishes.format === "pdf" ? t.dpiPdf : t.dpi}</label>
          <select
            id={`${id}-dpi`}
            value={wishes.dpi}
            onChange={(event) => change({ dpi: Number(event.target.value) })}
          >
            {RESOLUTIONS[wishes.format].map((dpi) => (
              <option key={dpi} value={dpi}>
                {dpi} dpi
              </option>
            ))}
          </select>
        </div>
        {wishes.format === "png" && (
          <label className="check">
            <input
              type="checkbox"
              checked={wishes.transparent}
              onChange={(event) => change({ transparent: event.target.checked })}
            />
            {t.transparent}
          </label>
        )}
        <div className="field">
          <label htmlFor={`${id}-title`}>
            {t.fileTitle} <span className="quiet">({t.optional})</span>
          </label>
          <input
            id={`${id}-title`}
            value={wishes.title}
            onChange={(event) => change({ title: event.target.value })}
          />
        </div>
        <div className="field">
          <label htmlFor={`${id}-author`}>
            {t.author} <span className="quiet">({t.optional})</span>
          </label>
          <input
            id={`${id}-author`}
            value={wishes.author}
            onChange={(event) => change({ author: event.target.value })}
          />
        </div>
        <div aria-live="polite" className="export-state">
          {start.error && <p className="bad">{start.error.message}</p>}
          {progress?.state === "running" && (
            <p>
              <progress value={progress.done} max={progress.total} />{" "}
              {t.working(progress.done, progress.total)}
            </p>
          )}
          {progress?.state === "ready" && progress.size !== null && (
            <p>
              {t.ready(fileSize(progress.size))}{" "}
              <a
                href={`/api/maps/exports/${progress.uid}/file`}
                download={progress.file ?? undefined}
              >
                {t.download}
              </a>
            </p>
          )}
          {progress?.state === "ready" &&
            wishes.format === "pdf" &&
            progress.dpi < wishes.dpi - 1 && <p className="quiet">{t.lower(progress.dpi)}</p>}
          {progress?.state === "failed" && <p className="bad">{progress.problem ?? t.failed}</p>}
          {progress && progress.problems.length > 0 && (
            <div className="notice">
              <span>
                {t.left}{" "}
                {progress.problems.map((one) => `${one.layer} (${one.problem})`).join("; ")}
              </span>
            </div>
          )}
        </div>
        <footer>
          {progress?.state === "running" && running ? (
            <button type="button" className="plain" onClick={() => void cancelExport(running)}>
              {t.stop}
            </button>
          ) : (
            <button type="button" className="plain" onClick={close}>
              {en.close}
            </button>
          )}
          <button type="submit" disabled={start.isPending || progress?.state === "running"}>
            {t.start}
          </button>
        </footer>
      </form>
    </Dialog>
  );
}
