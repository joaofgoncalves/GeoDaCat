import {
  Copy,
  FolderOpen,
  ImageDown,
  MapPin,
  SquaresIntersect,
  Table2,
  TriangleAlert,
} from "lucide-react";
import { type ReactNode, useState } from "react";
import type { Details } from "../api/client";
import { useDataset } from "../api/queries";
import { ExportDialog } from "../export/ExportDialog";
import { day, extent, fileSize, length, previewUrl } from "../format";
import { en, number } from "../i18n/en";
import { showOnMap } from "../map/camera";
import { useAccess, useOpenFolder } from "../network/access";
import { useAppState } from "../state/state";
import { copyText } from "../ui/copy";
import { KindIcon } from "../ui/KindIcon";
import { LargePreview } from "./LargePreview";

const t = en.details;
const SHORT_LIST = 60;

export function DetailsPanel() {
  const [state] = useAppState();
  const query = useDataset(state.selected);
  const dataset = state.selected ? query.data : undefined;
  return (
    <section className="panel details" aria-labelledby="details-title">
      <h2 id="details-title">{t.title}</h2>
      {dataset ? (
        <Content dataset={dataset} />
      ) : (
        <p className="quiet pad">{query.error ? query.error.message : t.empty}</p>
      )}
    </section>
  );
}

function Content({ dataset }: { dataset: Details }) {
  const [state, dispatch] = useAppState();
  const openFolder = useOpenFolder();
  const { is_host } = useAccess();
  const [exporting, setExporting] = useState(false);
  const { bounds } = dataset;
  const copy = async () => {
    await copyText((is_host ? null : dataset.network_path) ?? dataset.full_path);
    dispatch({ do: "notify", text: t.copied });
  };
  const openTable = () => dispatch({ do: "openTable", uid: dataset.uid, name: dataset.name });
  const overlapping = () =>
    dispatch({ do: "area", area: { type: "dataset", uid: dataset.uid }, name: dataset.name });
  return (
    <div className="details-body">
      <Preview dataset={dataset} />
      <h3 className="dataset-name">
        <KindIcon kind={dataset.kind} size={17} />
        {dataset.name}
      </h3>
      <div className="actions">
        <button type="button" onClick={() => openFolder(dataset.asset_uid)}>
          <FolderOpen size={15} /> {t.openFolder}
        </button>
        {dataset.kind !== "raster" && (
          <button type="button" className="plain" onClick={openTable}>
            <Table2 size={15} /> {t.openTable}
          </button>
        )}
        <button type="button" className="plain" onClick={copy}>
          <Copy size={15} /> {t.copyPath}
        </button>
        {dataset.preview === "ready" && (
          <button type="button" className="plain" onClick={() => setExporting(true)}>
            <ImageDown size={15} /> {en.export.one}
          </button>
        )}
        {bounds && state.map && (
          <button type="button" className="plain" onClick={() => showOnMap(bounds)}>
            <MapPin size={15} /> {t.zoom}
          </button>
        )}
        {bounds && (
          <button type="button" className="plain" onClick={overlapping}>
            <SquaresIntersect size={15} /> {t.overlapping}
          </button>
        )}
      </div>
      {exporting && <Export dataset={dataset} onClose={() => setExporting(false)} />}
      <Notices dataset={dataset} />
      <Facts dataset={dataset} />
      <Documents dataset={dataset} />
      <Fields dataset={dataset} />
      <Bands dataset={dataset} />
      <Siblings dataset={dataset} />
      <Copies dataset={dataset} />
      <Files dataset={dataset} />
    </div>
  );
}

function Export({ dataset, onClose }: { dataset: Details; onClose: () => void }) {
  const { uid, name, width, height } = dataset;
  return (
    <ExportDialog
      subject={{ uid, name }}
      example={{ uid, name }}
      count={1}
      placed={dataset.position === "located"}
      nativeSize={width && height ? Math.max(width, height) : null}
      onClose={onClose}
    />
  );
}

function Preview({ dataset }: { dataset: Details }) {
  const [large, setLarge] = useState(false);
  if (dataset.preview === "ready") {
    return (
      <figure className="preview">
        <button type="button" title={t.larger} onClick={() => setLarge(true)}>
          <img src={previewUrl(dataset)} alt={t.preview(dataset.name)} />
        </button>
        {large && <LargePreview dataset={dataset} onClose={() => setLarge(false)} />}
        {dataset.preview_partial && <figcaption>{t.partial[dataset.kind]}</figcaption>}
      </figure>
    );
  }
  if (dataset.kind === "table" || dataset.placement === "empty") return null;
  return (
    <p className="preview none quiet">
      {dataset.preview === "waiting"
        ? t.drawing
        : `${t.noPreview} ${dataset.preview_problem ?? ""}`}
    </p>
  );
}

function Notices({ dataset }: { dataset: Details }) {
  const found: string[] = [];
  const { placement, state, facts } = dataset;
  if (!dataset.online) found.push(t.notices.offline);
  if (state === "missing" || state === "waiting") found.push(t.notices[state]);
  if (state === "unreadable") found.push(`${t.notices.unreadable} ${dataset.problem ?? ""}`);
  if (dataset.position === "picture") found.push(t.notices.picture);
  else if (placement !== "placed" && placement !== "none") found.push(t.notices[placement]);
  if (facts.crs_assumed) found.push(t.notices.assumed);
  return found.map((text) => (
    <p key={text} className="notice">
      <TriangleAlert size={14} /> {text}
    </p>
  ));
}

function Section(props: { title: string; open?: boolean; children: ReactNode }) {
  return (
    <details className="section" open={props.open}>
      <summary>{props.title}</summary>
      {props.children}
    </details>
  );
}

function Facts({ dataset }: { dataset: Details }) {
  const { is_host } = useAccess();
  const { facts } = dataset;
  const crs = [dataset.crs_code, dataset.crs_name].filter(Boolean).join(", ");
  const { year, year_from } = dataset;
  const rows: [string, ReactNode][] = [
    [t.rows.theme, dataset.theme],
    [t.rows.year, year && `${year}${year_from ? `, ${t.yearFrom[year_from]}` : ""}`],
    [t.rows.format, dataset.format],
    [t.rows.geometry, dataset.geometry_type],
    [t.rows.features, dataset.feature_count === null ? null : number(dataset.feature_count)],
    [
      t.rows.pixels,
      dataset.width && dataset.height ? en.content.pixels(dataset.width, dataset.height) : null,
    ],
    [t.rows.pixel, dataset.pixel_size ? length(dataset.pixel_size) : null],
    [t.rows.crs, crs],
    [t.rows.extent, extent(dataset.bounds)],
    [t.rows.compression, facts.compression as string | null],
    [t.rows.overviews, (facts.overviews as number) || null],
    [t.rows.disk, fileSize(dataset.size)],
    [t.rows.changed, day(dataset.modified_at)],
    [t.rows.folder, (is_host ? null : dataset.network_path) ?? dataset.full_path],
    [t.rows.network, is_host && dataset.network_path !== dataset.full_path && dataset.network_path],
  ];
  return (
    <Section title={t.facts} open>
      <dl className="facts">
        {rows.map(
          ([name, value]) =>
            value && (
              <div key={name}>
                <dt>{name}</dt>
                <dd>{value}</dd>
              </div>
            ),
        )}
      </dl>
    </Section>
  );
}

function Documents({ dataset }: { dataset: Details }) {
  return dataset.documents.map((document) => (
    <Section key={document.id} title={`${t.metadata} (${document.standard})`} open>
      <dl className="facts stacked">
        {Object.entries(document.content).map(([name, values]) => (
          <div key={name}>
            <dt>{t.document[name] ?? name}</dt>
            <dd>
              {name === "keywords" || name === "topics" ? (
                <Tags words={values} />
              ) : (
                values.join("\n")
              )}
            </dd>
          </div>
        ))}
      </dl>
      <a
        className="original"
        href={`/api/documents/${document.id}`}
        target="_blank"
        rel="noreferrer"
      >
        {t.original} ({document.file})
      </a>
    </Section>
  ));
}

function Tags({ words }: { words: string[] }) {
  return (
    <span className="tags">
      {words.map((word) => (
        <span key={word}>{word}</span>
      ))}
    </span>
  );
}

interface Field {
  name: string;
  type: string;
}

function Fields({ dataset }: { dataset: Details }) {
  const fields = (dataset.facts.fields ?? []) as Field[];
  const all = (dataset.facts.field_count as number | undefined) ?? fields.length;
  if (fields.length === 0) return null;
  return (
    <Section title={`${t.fields} (${number(all)})`} open={fields.length <= 12}>
      <ul className="pairs">
        {fields.map((field) => (
          <li key={field.name}>
            <span>{field.name}</span>
            <span className="quiet">{field.type}</span>
          </li>
        ))}
      </ul>
      {all > fields.length && <p className="quiet pad">{t.more(all - fields.length)}</p>}
    </Section>
  );
}

interface Band {
  type: string;
  colour: string;
  description: string | null;
  unit: string | null;
  nodata: number | string | null;
}

function Bands({ dataset }: { dataset: Details }) {
  const bands = (dataset.facts.bands ?? []) as Band[];
  if (bands.length === 0) return null;
  const label = (band: Band) =>
    band.description ?? (band.colour === "Undefined" ? "" : band.colour);
  const properties = (band: Band) =>
    [band.type, band.unit, band.nodata === null ? null : t.nodata(band.nodata)]
      .filter(Boolean)
      .join(", ");
  return (
    <Section title={`${t.bands} (${number(dataset.band_count ?? bands.length)})`}>
      <ul className="pairs">
        {bands.map((band, i) => (
          <li key={i}>
            <span>
              {i + 1} {label(band)}
            </span>
            <span className="quiet">{properties(band)}</span>
          </li>
        ))}
      </ul>
    </Section>
  );
}

function Siblings({ dataset }: { dataset: Details }) {
  const [, dispatch] = useAppState();
  if (dataset.siblings.length === 0) return null;
  return (
    <Section title={`${t.siblings} (${number(dataset.siblings.length)})`} open>
      <ul className="siblings">
        {dataset.siblings.map((other) => (
          <li key={other.uid}>
            <button type="button" onClick={() => dispatch({ do: "select", uid: other.uid })}>
              <KindIcon kind={other.kind} /> {other.name}
            </button>
          </li>
        ))}
      </ul>
    </Section>
  );
}

function Copies({ dataset }: { dataset: Details }) {
  const [, dispatch] = useAppState();
  if (dataset.copies.length === 0) return null;
  return (
    <Section title={`${t.copies} (${number(dataset.copies.length)})`} open>
      <ul className="siblings">
        {dataset.copies.map((copy) => (
          <li key={copy.uid}>
            <button type="button" onClick={() => dispatch({ do: "select", uid: copy.uid })}>
              <span className="path">
                {copy.source_name} / {copy.path.replaceAll("/", " / ")}
              </span>
            </button>
          </li>
        ))}
      </ul>
    </Section>
  );
}

function Files({ dataset }: { dataset: Details }) {
  const files = dataset.members;
  if (files.length < 2) return null;
  return (
    <Section title={`${t.files} (${number(files.length)})`}>
      <ul className="pairs">
        {files.slice(0, SHORT_LIST).map((file) => (
          <li key={file}>
            <span>{file}</span>
          </li>
        ))}
      </ul>
      {files.length > SHORT_LIST && (
        <p className="quiet pad">{t.more(files.length - SHORT_LIST)}</p>
      )}
    </Section>
  );
}
