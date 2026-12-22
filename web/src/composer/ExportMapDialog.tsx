import { useQuery } from "@tanstack/react-query";
import { type FormEvent, useId, useState } from "react";
import { api, unwrap } from "../api/client";
import { useRows } from "../api/queries";
import { fileSize } from "../format";
import { en } from "../i18n/en";
import { Dialog } from "../ui/Dialog";
import { useOnline } from "./Basemap";
import type { MapDocument } from "./document";
import type { Chosen } from "./MapEditor";
import { cancelExport, useExport, useStartExport, type Wishes } from "./queries";

const t = en.composer.exporting;
export function estimate(doc: MapDocument, format: Required<Wishes>["format"], dpi: number) {
  const width = Math.round((doc.page.width * dpi) / 25.4),
    height = Math.round((doc.page.height * dpi) / 25.4);
  const vector = format === "svg" || format === "pdf";
  const ratio = { png: 1.3, tiff: 1.5, jpeg: 0.38, svg: 1.8, pdf: 0.8 }[format];
  const coverage =
    doc.frames.reduce((total, f) => total + f.box.width * f.box.height, 0) /
    (doc.page.width * doc.page.height);
  const area = width * height * Math.min(1, coverage);
  const raster =
    doc.layers.some((l) => l.visible && (l.kind === "raster" || l.kind === "relief")) ||
    doc.frames.some((f) => !["none", "outline", "streets", "grey", "dark"].includes(f.basemap));
  const bytes = Math.round(
    16000 + (vector ? Math.min(area, 64000000) : area) * (raster ? ratio : 0.08),
  );
  return { width, height, bytes, vector, tooBig: !vector && width * height > 200000000 };
}

/** Writes the saved map into a file, in the background, and offers it when it is ready. */
export function ExportMapDialog({
  uid,
  doc,
  name,
  onClose,
  onChoose,
}: {
  uid: string;
  doc: MapDocument;
  name: string;
  onClose: () => void;
  onChoose: (target: Chosen) => void;
}) {
  const id = useId();
  const online = useOnline();
  const [wishes, setWishes] = useState<Required<Wishes>>({
    series: null,
    format: "pdf",
    dpi: 300,
    online,
    transparent: false,
    title: "",
    author: "",
  });
  const vectors = doc.layers.filter(
    (l) =>
      l.kind === "vector" &&
      l.visible &&
      doc.frames.some((f) => f.role === "map" && !f.hidden_layers.includes(l.id)),
  );
  const target = vectors.find((l) => l.id === wishes.series?.layer);
  const [custom, setCustom] = useState(false);
  const [copied, setCopied] = useState("");
  const size = estimate(doc, wishes.format, wishes.dpi);
  async function copy(url: string) {
    try {
      const data = fetch(url).then((response) => {
        if (!response.ok) throw Error();
        return response.blob();
      });
      await navigator.clipboard.write([new ClipboardItem({ "image/png": data })]);
      setCopied(t.copied);
    } catch {
      setCopied(t.noCopy);
    }
  }
  const dpi = wishes.dpi;
  const findings = useQuery({
    queryKey: ["map-check", uid, doc, dpi],
    queryFn: () => unwrap(api.POST("/api/maps/check", { body: { map: uid, wishes: { dpi } } })),
    enabled: dpi >= 50 && dpi <= 1200,
    retry: false,
  });
  const start = useStartExport();
  const [running, setRunning] = useState<string | null>(null);
  const progress = useExport(running).data;
  const change = (part: Partial<Wishes>) => {
    setWishes({ ...wishes, ...part });
    setRunning(null);
    setCopied("");
  };
  const submit = (event: FormEvent) => {
    event.preventDefault();
    setCopied("");
    start.mutate({ map: uid, wishes }, { onSuccess: (state) => setRunning(state.uid) });
  };
  const close = () => {
    if (running && progress?.state === "running") void cancelExport(running);
    onClose();
  };
  return (
    <Dialog title={t.title(name)} open onClose={close}>
      <form onSubmit={submit}>
        <fieldset
          disabled={progress?.state === "running" || start.isPending}
          className="map-output"
        >
          {findings.error && <p role="alert">{findings.error.message}</p>}
          {findings.data && findings.data.length > 0 && (
            <div className="print-check">
              <strong>{t.check}</strong>
              {findings.data.map((f) => {
                const item = doc.elements.find((e) => e.id === f.id);
                const title = f.name || (item ? en.composer.elementKinds[item.kind] : f.id);
                return (
                  <button
                    key={f.id + f.reason}
                    type="button"
                    className="plain"
                    onClick={() => {
                      onClose();
                      onChoose({ id: f.id, kind: f.kind });
                    }}
                  >
                    {title} · {t.findings[f.reason]}
                  </button>
                );
              })}
            </div>
          )}
          {vectors.length > 0 && (
            <fieldset className="choices">
              <legend>{t.series}</legend>
              <label>
                {t.indexLayer}
                <select
                  value={wishes.series?.layer ?? ""}
                  onChange={(e) =>
                    change({
                      series: e.target.value
                        ? {
                            layer: e.target.value,
                            field: "",
                            fixed: false,
                            fade: false,
                            group: false,
                          }
                        : null,
                    })
                  }
                >
                  <option value="">{t.single}</option>
                  {vectors.map((l) => (
                    <option key={l.id} value={l.id}>
                      {l.name || l.id}
                    </option>
                  ))}
                </select>
              </label>
              {wishes.series && target?.kind === "vector" && (
                <SeriesSettings
                  uid={target.dataset}
                  series={wishes.series}
                  set={(series) => change({ series })}
                />
              )}
            </fieldset>
          )}
          <fieldset className="choice formats">
            <legend>{t.format}</legend>
            {(["pdf", "png", "tiff", "jpeg", "svg"] as const).map((format) => (
              <label key={format}>
                <input
                  type="radio"
                  name={`${id}-format`}
                  checked={wishes.format === format}
                  onChange={() => change({ format })}
                />
                <span>
                  {t.formats[format].name}
                  <small>{t.formats[format].use}</small>
                </span>
              </label>
            ))}
          </fieldset>
          <div className="field">
            <label htmlFor={`${id}-dpi`}>{size.vector ? t.dpiPdf : t.dpi}</label>
            <select
              id={`${id}-dpi`}
              value={custom ? "custom" : wishes.dpi}
              onChange={(event) => {
                const own = event.target.value === "custom";
                setCustom(own);
                if (!own) change({ dpi: Number(event.target.value) });
              }}
            >
              {[96, 150, 300, 600].map((dpi) => (
                <option key={dpi} value={dpi}>
                  {dpi} dpi
                </option>
              ))}
              <option value="custom">{t.custom}</option>
            </select>
            {custom && (
              <input
                type="number"
                min={50}
                max={1200}
                required
                aria-label={t.customDpi}
                value={wishes.dpi || ""}
                onChange={(e) => change({ dpi: Number(e.target.value) })}
              />
            )}
          </div>
          <p className="quiet">{t.sizeHint(size.width, size.height, fileSize(size.bytes))}</p>
          {size.tooBig && <p role="alert">{t.tooBig}</p>}
          {wishes.format === "tiff" && <p>{t.georef}</p>}
          {(wishes.format === "png" || wishes.format === "tiff") && (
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
        </fieldset>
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
              {!wishes.series && wishes.format === "png" && (
                <button
                  type="button"
                  onClick={() => void copy(`/api/maps/exports/${progress.uid}/file`)}
                >
                  {t.copy}
                </button>
              )}
              <span>{copied}</span>
            </p>
          )}
          {progress?.state === "ready" && size.vector && progress.dpi < wishes.dpi - 1 && (
            <p className="quiet">{t.lower(progress.dpi)}</p>
          )}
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
          <button
            type="submit"
            disabled={
              findings.isFetching || size.tooBig || start.isPending || progress?.state === "running"
            }
          >
            {t.start}
          </button>
        </footer>
      </form>
    </Dialog>
  );
}

type Series = NonNullable<Wishes["series"]>;
function SeriesSettings({
  uid,
  series,
  set,
}: {
  uid: string;
  series: Series;
  set: (s: Series) => void;
}) {
  const rows = useRows(uid, { sort: null, text: "", descending: false }, 0, 0);
  return (
    <>
      <p>{t.seriesHelp}</p>
      <label>
        {t.seriesTitle}
        <select
          value={series.field}
          onChange={(e) => set({ ...series, field: e.target.value, group: false })}
        >
          <option value="">{t.featureId}</option>
          {rows.head?.columns.map((c) => (
            <option key={c.name} value={c.name}>
              {c.alias || c.name}
            </option>
          ))}
        </select>
      </label>
      {(["group", "fixed", "fade"] as const).map((key) => (
        <label className="check" key={key}>
          <input
            type="checkbox"
            disabled={key === "group" && !series.field}
            checked={series[key]}
            onChange={(e) => set({ ...series, [key]: e.target.checked })}
          />
          {t[key]}
        </label>
      ))}
    </>
  );
}
