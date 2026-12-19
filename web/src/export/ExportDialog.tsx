import { zipSync } from "fflate";
import { type FormEvent, useId, useRef, useState } from "react";
import { explain } from "../api/client";
import { en, number } from "../i18n/en";
import { useAppState } from "../state/state";
import { Dialog } from "../ui/Dialog";
import {
  canBeTransparent,
  convert,
  type ExportSettings,
  exportUrl,
  fileNames,
  hasQuality,
  hasResolution,
  isPossible,
  LARGEST,
  pixels,
  remember,
  remembered,
  sides,
} from "./settings";

const t = en.export;
const FORMATS = ["png", "jpeg", "webp", "tiff"] as const;
const RESOLUTIONS = [96, 150, 300, 600];

export interface Subject {
  uid: string;
  name: string;
}

interface Props {
  /** One dataset, or the function that fetches all results. */
  subject: Subject | (() => Promise<Subject[]>);
  count: number;
  /** Width divided by height, when it is known. */
  aspect?: number;
  /** Longer side of the raster itself. */
  nativeSize?: number | null;
  onClose: () => void;
}

export function ExportDialog({ subject, count, aspect = 1, nativeSize, onClose }: Props) {
  const id = useId();
  const [settings, setSettings] = useState(remembered);
  const [progress, setProgress] = useState<{ done: number; all: number } | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const stop = useRef<AbortController | null>(null);
  const [, dispatch] = useAppState();
  const change = (part: Partial<ExportSettings>) => setSettings({ ...settings, ...part });
  const single = typeof subject !== "function";
  const longer = pixels(settings);
  const possible = isPossible(settings);

  const close = () => {
    stop.current?.abort();
    onClose();
  };
  const submit = async (event: FormEvent) => {
    event.preventDefault();
    remember(settings);
    setProblem(null);
    const control = new AbortController();
    stop.current = control;
    try {
      const subjects = single ? [subject] : await subject();
      const names = fileNames(
        subjects.map((one) => one.name),
        settings.format,
      );
      const files: Record<string, Uint8Array> = {};
      let failed = 0;
      for (const [i, one] of subjects.entries()) {
        setProgress({ done: i, all: subjects.length });
        const answer = await fetch(exportUrl(one.uid, settings), { signal: control.signal });
        if (answer.ok) {
          files[names[i] ?? one.uid] = new Uint8Array(await answer.arrayBuffer());
        } else if (single) {
          throw new Error(explain(await answer.json().catch(() => null)));
        } else failed += 1;
      }
      const [first] = Object.entries(files);
      if (!first) throw new Error(t.nothing);
      if (single) save(new Blob([first[1] as BlobPart]), first[0]);
      // Pictures are compressed already, so packing them again only takes time.
      else save(new Blob([zipSync(files, { level: 0 }) as BlobPart]), t.zipName);
      const saved = Object.keys(files).length;
      dispatch({ do: "notify", text: t.saved(saved, failed), bad: failed > 0 });
      onClose();
    } catch (error) {
      if (!control.signal.aborted) setProblem((error as Error).message);
    } finally {
      setProgress(null);
    }
  };

  const [width, height] = sides(settings, aspect);
  const inches = longer / settings.dpi;
  return (
    <Dialog title={single ? t.titleOne(subject.name) : t.titleAll(count)} open onClose={close}>
      <form onSubmit={submit} className="export">
        <fieldset className="choice">
          <legend>{t.format}</legend>
          {FORMATS.map((format) => (
            <label key={format}>
              <input
                type="radio"
                name="format"
                checked={settings.format === format}
                onChange={() => change({ format })}
              />
              <span>
                {t.formats[format].name}
                <small>{t.formats[format].use}</small>
              </span>
            </label>
          ))}
        </fieldset>
        <div className="two-columns">
          <div className="field">
            <label htmlFor={`${id}-size`}>{t.size}</label>
            <div className="joined">
              <input
                id={`${id}-size`}
                type="number"
                step="any"
                min={0}
                value={Number.isNaN(settings.size) ? "" : settings.size}
                onChange={(event) => change({ size: event.target.valueAsNumber })}
              />
              <select
                aria-label={t.unit}
                value={settings.unit}
                onChange={(event) =>
                  setSettings(convert(settings, event.target.value as ExportSettings["unit"]))
                }
              >
                {(["px", "cm", "in"] as const).map((unit) => (
                  <option key={unit} value={unit}>
                    {t.units[unit]}
                  </option>
                ))}
              </select>
            </div>
          </div>
          <div className="field">
            <label htmlFor={`${id}-dpi`}>{t.resolution}</label>
            <div className="joined">
              <input
                id={`${id}-dpi`}
                type="number"
                min={30}
                max={1200}
                list={`${id}-resolutions`}
                value={Number.isNaN(settings.dpi) ? "" : settings.dpi}
                disabled={settings.unit === "px" && !hasResolution(settings)}
                onChange={(event) => change({ dpi: event.target.valueAsNumber })}
              />
              <span className="quiet">{t.dpi}</span>
            </div>
            <datalist id={`${id}-resolutions`}>
              {RESOLUTIONS.map((dpi) => (
                <option key={dpi} value={dpi} />
              ))}
            </datalist>
          </div>
        </div>
        {hasQuality(settings) && (
          <div className="field">
            <label htmlFor={`${id}-quality`}>
              {t.quality} <output>{settings.quality}</output>
            </label>
            <input
              id={`${id}-quality`}
              type="range"
              min={10}
              max={100}
              step={5}
              value={settings.quality}
              onChange={(event) => change({ quality: event.target.valueAsNumber })}
            />
            <small>{t.qualityHint}</small>
          </div>
        )}
        {canBeTransparent(settings) && (
          <label className="check">
            <input
              type="checkbox"
              checked={settings.transparent}
              onChange={(event) => change({ transparent: event.target.checked })}
            />
            {t.transparent}
          </label>
        )}
        <p className={possible ? "outcome" : "outcome bad"} role="status">
          {possible
            ? `${single ? t.sides(width, height) : t.longer(longer)} ${
                hasResolution(settings) ? t.printed(inches * 2.54, settings.dpi) : t.noDpi
              }`
            : t.limit(LARGEST)}
        </p>
        {possible && nativeSize && longer > nativeSize && (
          <p className="quiet">{t.enlarged(nativeSize)}</p>
        )}
        {problem && (
          <p className="bad" role="alert">
            {problem}
          </p>
        )}
        {progress && progress.all > 1 && (
          <div className="progress">
            <progress max={progress.all} value={progress.done} aria-label={t.working} />
            <span>{t.progress(progress.done, progress.all)}</span>
          </div>
        )}
        <footer>
          <button type="button" className="plain" onClick={close}>
            {en.cancel}
          </button>
          <button type="submit" disabled={!possible || progress !== null}>
            {progress ? t.working : single ? t.submit : t.submitAll(number(count))}
          </button>
        </footer>
      </form>
    </Dialog>
  );
}

function save(data: Blob, name: string) {
  const link = document.createElement("a");
  link.href = URL.createObjectURL(data);
  link.download = name;
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 60_000);
}
