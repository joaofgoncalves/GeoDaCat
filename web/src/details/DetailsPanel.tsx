import { useQuery } from "@tanstack/react-query";
import {
  Copy,
  FolderOpen,
  Lightbulb,
  MapPin,
  Pencil,
  ScanSearch,
  SquaresIntersect,
  Table2,
  TriangleAlert,
} from "lucide-react";
import { type ReactNode, useState } from "react";
import { api, type Details, unwrap } from "../api/client";
import { useDataset } from "../api/queries";
import { MapButtons } from "../composer/MapButtons";
import { ExportDialog } from "../export/ExportDialog";
import { ExportMenu } from "../export/ExportMenu";
import { day, extent, fileSize, hasTable, length, moment, sceneName, shownName } from "../format";
import { en, number } from "../i18n/en";
import { useAccess, useOpenFolder } from "../network/access";
import { factsOf, isPictures } from "../online/facts";
import { ShowOnMap } from "../online/ServicesPanel";
import { EditDialog } from "../organise/EditDialog";
import { hasCoordinates, PlaceDialog } from "../organise/PlaceDialog";
import { RepairDialog } from "../repair/RepairDialog";
import { useLayout, useShowOnMap } from "../shell/layout";
import { PaneButtons } from "../shell/PaneButtons";
import { useAppState } from "../state/state";
import { copyText } from "../ui/copy";
import { Fold } from "../ui/Fold";
import { KindIcon } from "../ui/KindIcon";
import { Own } from "./Own";
import { Preview } from "./Preview";
import { missingLayers, ProjectLayers } from "./ProjectLayers";
import { ThemeOf } from "./ThemeOf";

const t = en.details;
const SHORT_LIST = 60;

export function DetailsPanel() {
  const [state] = useAppState();
  const query = useDataset(state.selected);
  const dataset = query.data?.uid === state.selected ? query.data : undefined;
  return (
    <section className="panel details" aria-labelledby="details-title">
      <header className="pane-head">
        <h2 id="details-title">{t.title}</h2>
        <PaneButtons pane="details" />
      </header>
      {dataset ? (
        <Content dataset={dataset} />
      ) : (
        <p className="quiet pad">{query.error ? query.error.message : t.empty}</p>
      )}
    </section>
  );
}

function Content({ dataset }: { dataset: Details }) {
  const [, dispatch] = useAppState();
  const showOnMap = useShowOnMap();
  const openFolder = useOpenFolder();
  const { is_host, may_change } = useAccess();
  const [exporting, setExporting] = useState(false);
  const [editing, setEditing] = useState(false);
  const [[lookOf, chosenLook], setLook] = useState(["", ""]);
  const look = lookOf === dataset.uid ? chosenLook : "";
  const layout = useLayout();
  const { bounds } = dataset;
  const service = factsOf(dataset);
  const copy = async () => {
    await copyText(addressOf(dataset, is_host));
    dispatch({ do: "notify", text: service ? en.services.copied : t.copied });
  };
  const openTable = () => dispatch({ do: "openTable", uid: dataset.uid, name: dataset.name });
  const overlapping = () =>
    dispatch({ do: "area", area: { type: "dataset", uid: dataset.uid }, name: dataset.name });
  return (
    <div className="details-body">
      <Preview dataset={dataset} look={look} onLook={(one) => setLook([dataset.uid, one])} />
      <h3 className="dataset-name">
        <KindIcon kind={dataset.kind} size={17} />
        <span>
          {shownName(dataset)}
          {dataset.title && <small>{dataset.name}</small>}
        </span>
      </h3>
      <div className="actions">
        {service && dataset.online && (
          <ShowOnMap
            uid={dataset.uid}
            name={shownName(dataset)}
            pictures={isPictures(service.kind)}
            withText
          />
        )}
        {dataset.format !== "PostGIS" && !service && (
          <button type="button" onClick={() => openFolder(dataset.asset_uid)}>
            <FolderOpen size={15} /> {t.openFolder}
          </button>
        )}
        {layout && !service && canLookInto(dataset) && (
          <button
            type="button"
            className="plain"
            title={isVector(dataset) ? en.vectorLayer.openHint : en.image.openHint}
            onClick={() => {
              layout.open("map");
              dispatch({
                do: "image",
                image: {
                  uid: dataset.uid,
                  name: sceneName(dataset),
                  isVector: isVector(dataset),
                },
              });
            }}
          >
            <ScanSearch size={15} /> {en.image.open}
          </button>
        )}
        {hasTable(dataset) && (
          <button type="button" className="plain" onClick={openTable}>
            <Table2 size={15} /> {t.openTable}
          </button>
        )}
        <button type="button" className="plain" onClick={copy}>
          <Copy size={15} /> {service ? en.services.copy : t.copyPath}
        </button>
        {may_change && <MapButtons what={{ uids: [dataset.uid] }} />}
        <ExportMenu
          className="plain"
          label={en.exportMenu.one}
          withText
          what={() => ({ uids: [dataset.uid] })}
          count={1}
          name={shownName(dataset)}
          kind={dataset.kind}
          onPictures={dataset.preview === "ready" ? () => setExporting(true) : undefined}
        />
        {may_change && (
          <button type="button" className="plain" onClick={() => setEditing(true)}>
            <Pencil size={14} /> {t.edit}
          </button>
        )}
        {bounds && showOnMap && (
          <button type="button" className="plain" onClick={() => showOnMap(bounds)}>
            <MapPin size={15} /> {service ? en.webLayers.fit : t.zoom}
          </button>
        )}
        {bounds && (
          <button type="button" className="plain" onClick={overlapping}>
            <SquaresIntersect size={15} /> {t.overlapping}
          </button>
        )}
      </div>
      {exporting && <Export dataset={dataset} look={look} onClose={() => setExporting(false)} />}
      {editing && (
        <EditDialog
          what={{ uids: [dataset.uid] }}
          count={1}
          dataset={dataset}
          onClose={() => setEditing(false)}
        />
      )}
      <Notices dataset={dataset} />
      <Own dataset={dataset} />
      {dataset.kind === "project" && (
        <Section
          id="layers"
          title={`${t.project.layers} (${number(dataset.feature_count ?? 0)})`}
          open
        >
          <ProjectLayers dataset={dataset} />
        </Section>
      )}
      <Acquisition dataset={dataset} />
      <Facts dataset={dataset} onEdit={may_change ? () => setEditing(true) : undefined} />
      <Documents dataset={dataset} />
      <Fields dataset={dataset} />
      <Bands dataset={dataset} />
      <Siblings dataset={dataset} />
      <UsedIn dataset={dataset} />
      <InMaps uid={dataset.uid} />
      <Copies dataset={dataset} />
      <Files dataset={dataset} />
    </div>
  );
}

function Export({
  dataset,
  look,
  onClose,
}: {
  dataset: Details;
  look: string;
  onClose: () => void;
}) {
  const { uid, name, width, height } = dataset;
  return (
    <ExportDialog
      look={look}
      subject={{ uid, name }}
      example={{ uid, name }}
      count={1}
      placed={dataset.position === "located"}
      nativeSize={width && height ? Math.max(width, height) : null}
      onClose={onClose}
    />
  );
}

/** Drawings have shapes too, when GDAL reads them. */
const isVector = ({ kind, format }: Details) => kind === "vector" || format === "DXF";

/** Where it is, for the people at this computer. A web service has its address. */
const addressOf = (dataset: Details, isHost: boolean) =>
  factsOf(dataset)
    ? dataset.full_path.replace(/^\w+:(?=https?:)/, "").replace(/#[^#]*$/, "")
    : ((isHost ? null : dataset.network_path) ?? dataset.full_path);

/** Data that can be shown on the map itself, pixel by pixel or shape by shape. */
const canLookInto = (dataset: Details) =>
  dataset.position === "located" &&
  !dataset.drawn_place &&
  dataset.online &&
  (isVector(dataset) || (dataset.kind === "raster" && !!dataset.facts.transform));

/** Data that may need a word from the user about where it is. */
const unplaced = ["missing", "doubtful", "picture"];

function Notices({ dataset }: { dataset: Details }) {
  const [finding, setFinding] = useState(false);
  const [placing, setPlacing] = useState(false);
  const { may_change } = useAccess();
  const found: string[] = [];
  const { placement, state, facts } = dataset;
  const isService = factsOf(dataset) !== null;
  if (!dataset.online) found.push(isService ? en.services.away : t.notices.offline);
  if (state === "missing" && isService) found.push(en.services.goneLayer);
  else if (state === "missing" && dataset.problem) found.push(dataset.problem);
  else if (state === "missing" || state === "waiting") found.push(t.notices[state]);
  if (state === "unreadable") found.push(`${t.notices.unreadable} ${dataset.problem ?? ""}`);
  if (dataset.position === "picture") found.push(t.notices.picture);
  else if (placement === "no-crs" && !hasCoordinates(dataset)) found.push(t.notices.nowhere);
  else if (placement !== "placed" && placement !== "none") found.push(t.notices[placement]);
  if (facts.crs_assumed) found.push(t.notices.assumed);
  const advice = dataset.hints.map((hint) => t.hints[hint]).filter(Boolean);
  const gone = missingLayers(dataset);
  if (gone > 0) found.push(t.project.missing(gone));
  return (
    <>
      {found.map((text) => (
        <p key={text} className="notice">
          <TriangleAlert size={14} /> {text}
        </p>
      ))}
      {advice.map((text) => (
        <p key={text} className="notice mild">
          <Lightbulb size={14} /> {text}
        </p>
      ))}
      {may_change && !isService && (state === "missing" || !dataset.online) && (
        <button type="button" className="plain" onClick={() => setFinding(true)}>
          {t.find}
        </button>
      )}
      {may_change && (dataset.own_place || unplaced.includes(dataset.scanned_position)) && (
        <button type="button" className="plain" onClick={() => setPlacing(true)}>
          <MapPin size={14} /> {dataset.own_place ? t.placeAgain : t.place}
        </button>
      )}
      {placing && (
        <PlaceDialog
          what={{ uids: [dataset.uid] }}
          count={1}
          dataset={dataset}
          onClose={() => setPlacing(false)}
        />
      )}
      {finding && (
        <RepairDialog
          asset={{ uid: dataset.asset_uid, name: dataset.name }}
          onClose={() => setFinding(false)}
        />
      )}
    </>
  );
}

interface SectionProps {
  id: string;
  title: string;
  open?: boolean;
  children: ReactNode;
}

function Section({ id, title, open = false, children }: SectionProps) {
  return (
    <Fold id={`details.${id}`} className="section" open={open} summary={title}>
      {children}
    </Fold>
  );
}

const countName = ({ kind }: Details) =>
  ({
    pointcloud: t.rows.points,
    mesh: t.rows.triangles,
    cad: t.rows.objects,
    project: t.project.layers,
  })[kind as string] ?? t.rows.features;

interface Share {
  name: string;
  share: number;
  colour?: string;
}

/** What only point clouds and 3D models have. */
function solidRows({ kind, facts, position }: Details): [string, ReactNode][] {
  if (["raster", "vector", "table"].includes(kind)) return [];
  const metres = (value: number) => `${Number(value.toFixed(2)).toLocaleString("en-GB")} m`;
  const range = facts.heights as [number, number] | null | undefined;
  const size = facts.size as number[] | undefined;
  const density = facts.density as number | null | undefined;
  const tiles = facts.tiles as number | undefined;
  const classes = (facts.classes ?? []) as Share[];
  const kinds = (facts.kinds ?? []) as { name: string; count: number }[];
  const percent = (share: number) => (share < 0.01 ? "under 1%" : `${Math.round(share * 100)}%`);
  return [
    [t.rows.density, density && position === "located" && t.density(density)],
    [t.rows.heights, range && `${metres(range[0])} to ${metres(range[1])}`],
    [t.rows.measures, size && position !== "located" && size.map(metres).join(" × ")],
    [
      t.rows.classes,
      classes.length > 0 && (
        <ul className="classes">
          {classes.map((c) => (
            <li key={c.name}>
              {c.colour && <span className="swatch" style={{ background: c.colour }} />}
              {c.name} {percent(c.share)}
            </li>
          ))}
        </ul>
      ),
    ],
    [
      kind === "cad" ? t.rows.contents : t.rows.objects,
      kinds.map((k) => `${k.name} ${number(k.count)}`).join(", "),
    ],
    [t.rows.colours, kind === "pointcloud" && facts.has_colours === true && t.hasColours],
    [t.rows.textures, (facts.textures as number) || null],
    [t.rows.tiles, tiles ? t.tiles(tiles, facts.levels as number) : null],
    [t.rows.scans, (facts.scan_count as number) || null],
    [t.rows.version, facts.version as string | null],
    [t.rows.title, facts.title as string | null],
    [t.rows.units, facts.units as string | null],
    [t.rows.software, facts.software as string | null],
  ];
}

/** When, by what and how an image was taken. */
function Acquisition({ dataset }: { dataset: Details }) {
  const { scene, acquired } = dataset;
  if (!scene || !acquired) return null;
  const r = t.sceneRows;
  const isPath = scene.tile?.includes("/");
  const rows: [string, ReactNode][] = [
    [r.acquired, moment(acquired) + (dataset.acquired_from === "name" ? `, ${t.byName}` : "")],
    [r.satellite, scene.satellite ?? scene.mission],
    [r.sensor, scene.sensor],
    [r.level, scene.level],
    [r.mode, scene.mode],
    [r.cloud, scene.cloud == null ? null : `${Number(scene.cloud.toFixed(1))}%`],
    [isPath ? r.pathRow : r.tile, scene.tile],
    [r.orbit, t.orbit(scene.orbit, scene.direction)],
    [r.sun, scene.sun_elevation == null ? null : t.sun(scene.sun_elevation, scene.sun_azimuth)],
    [r.product, scene.product],
  ];
  return (
    <Section id="scene" title={t.scene} open>
      <Rows rows={rows} />
    </Section>
  );
}

function Rows({ rows }: { rows: [string, ReactNode][] }) {
  return (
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
  );
}

/** The terms of a service are often only an address. */
const linked = (text: string | undefined) =>
  text && /^https?:\/\/\S+$/.test(text) ? (
    <a href={text} target="_blank" rel="noreferrer">
      {text}
    </a>
  ) : (
    text
  );

const yours = (own: string | number | null | undefined) => (own == null ? "" : `, ${t.yours}`);

function Facts({ dataset, onEdit }: { dataset: Details; onEdit: (() => void) | undefined }) {
  const { is_host } = useAccess();
  const { facts } = dataset;
  const service = factsOf(dataset);
  const crs = [dataset.crs_code, dataset.crs_name].filter(Boolean).join(", ");
  const { year, year_from } = dataset;
  const rows: [string, ReactNode][] = [
    [t.rows.theme, <ThemeOf key={dataset.uid} dataset={dataset} onEdit={onEdit} />],
    [
      t.rows.year,
      year && `${year}${year_from ? `, ${t.yearFrom[year_from]}` : ""}${yours(dataset.own.year)}`,
    ],
    [t.rows.format, dataset.format],
    [t.rows.geometry, dataset.geometry_type],
    [countName(dataset), dataset.feature_count === null ? null : number(dataset.feature_count)],
    [
      t.rows.pixels,
      dataset.width && dataset.height ? en.content.pixels(dataset.width, dataset.height) : null,
    ],
    [t.rows.pixel, dataset.pixel_size ? length(dataset.pixel_size) : null],
    ...solidRows(dataset),
    [t.rows.comment, facts.comment as string | null],
    [t.rows.crs, crs && crs + (dataset.own_place && !dataset.drawn_place ? `, ${t.yours}` : "")],
    [t.rows.extent, extent(dataset.bounds)],
    [t.rows.compression, facts.compression as string | null],
    [t.rows.overviews, (facts.overviews as number) || null],
    [t.rows.disk, dataset.size > 0 && fileSize(dataset.size)],
    [service ? t.rows.asked : t.rows.changed, day(dataset.modified_at)],
    [service ? t.rows.address : t.rows.folder, addressOf(dataset, is_host)],
    [t.rows.layerName, service?.layer],
    [t.rows.credit, service?.credit],
    [t.rows.terms, service && linked(service.terms)],
    [
      t.rows.network,
      is_host && !service && dataset.network_path !== dataset.full_path && dataset.network_path,
    ],
  ];
  return (
    <Section id="facts" title={t.facts} open>
      <Rows rows={rows} />
    </Section>
  );
}

function Documents({ dataset }: { dataset: Details }) {
  return dataset.documents.map((document) => (
    <Section key={document.id} id="metadata" title={`${t.metadata} (${document.standard})`} open>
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
    <Section id="fields" title={`${t.fields} (${number(all)})`} open={fields.length <= 12}>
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
  meaning?: string | null;
  wavelength?: number | null;
}

function Bands({ dataset }: { dataset: Details }) {
  const bands = (dataset.facts.bands ?? []) as Band[];
  if (bands.length === 0) return null;
  const label = (band: Band) =>
    [
      band.description ?? (band.colour === "Undefined" ? "" : band.colour),
      band.meaning && t.bandNames[band.meaning],
    ]
      .filter(Boolean)
      .join(", ");
  const properties = (band: Band) =>
    [
      band.wavelength && t.wavelength(band.wavelength),
      band.type,
      band.unit,
      band.nodata === null ? null : t.nodata(band.nodata),
    ]
      .filter(Boolean)
      .join(", ");
  return (
    <Section id="bands" title={`${t.bands} (${number(dataset.band_count ?? bands.length)})`}>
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
    <Section id="siblings" title={`${t.siblings} (${number(dataset.siblings.length)})`} open>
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

function UsedIn({ dataset }: { dataset: Details }) {
  const [, dispatch] = useAppState();
  if (dataset.used_in.length === 0) return null;
  return (
    <Section id="used" title={`${t.project.usedIn} (${number(dataset.used_in.length)})`} open>
      <ul className="siblings">
        {dataset.used_in.map((project) => (
          <li key={project.uid}>
            <button
              type="button"
              title={project.path}
              onClick={() => dispatch({ do: "select", uid: project.uid })}
            >
              <KindIcon kind="project" /> {project.name}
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
    <Section id="copies" title={`${t.copies} (${number(dataset.copies.length)})`} open>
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
    <Section id="files" title={`${t.files} (${number(files.length)})`}>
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

/** The maps of the composer that show this dataset. */
function InMaps({ uid }: { uid: string }) {
  const [, dispatch] = useAppState();
  const maps = useQuery({
    queryKey: ["maps", "showing", uid],
    queryFn: () => unwrap(api.GET("/api/maps/showing/{uid}", { params: { path: { uid } } })),
  }).data;
  if (!maps || maps.length === 0) return null;
  return (
    <Section id="maps" title={`${en.composer.inMaps} (${number(maps.length)})`} open>
      <ul className="uses">
        {maps.map((map) => (
          <li key={map.uid}>
            <button
              type="button"
              className="text-button"
              onClick={() => dispatch({ do: "workspace", workspace: "maps", map: map.uid })}
            >
              {map.name}
            </button>
          </li>
        ))}
      </ul>
    </Section>
  );
}
