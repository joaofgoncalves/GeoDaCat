import { useMutation } from "@tanstack/react-query";
import { Crosshair, Minus, Plus, Trash2 } from "lucide-react";
import { type ReactNode, useEffect, useId, useState } from "react";
import { api, explain, unwrap } from "../api/client";
import type { components } from "../api/schema";
import { en } from "../i18n/en";
import { Basemap } from "./Basemap";
import {
  ANCHORS,
  type Anchor,
  addInset,
  addRelief,
  changeElement,
  changeFrame,
  changeLayer,
  copyStyle,
  type Element,
  groupedScale,
  isLandscape,
  type Layer,
  type MapDocument,
  type MapFrame,
  readScale,
  removeElement,
  removeInset,
  resize,
  SCALES,
  SIZES,
  sizeName,
  turn,
  zoomed,
} from "./document";
import type { Chosen } from "./MapEditor";
import { Notes } from "./notes/Notes";
import { Personal, Remember } from "./Personal";
import { type FramePicture, useFit } from "./queries";
import { Choice, Select } from "./style/Controls";
import { LegendSettings } from "./style/Legend";
import { Qgis } from "./style/Qgis";
import { Raster } from "./style/Raster";
import { Shape, Vector } from "./style/Vector";

const t = en.composer;
const FONTS = [
  "Segoe UI",
  "Arial",
  "Calibri",
  "Times New Roman",
  "Georgia",
  "IBM Plex Sans Condensed",
  "IBM Plex Serif",
  "IBM Plex Mono",
] as const;

interface Props {
  uid: string;
  doc: MapDocument;
  chosen: Chosen;
  pictures: Record<string, FramePicture>;
  onChange: (doc: MapDocument) => void;
  onChoose: (chosen: Chosen) => void;
}

/** The settings of whatever is chosen on the page; of the page when nothing is. */
export function Settings({ uid, doc, chosen, pictures, onChange, onChoose }: Props) {
  const layer = chosen?.kind === "layer" ? doc.layers.find((l) => l.id === chosen.id) : undefined;
  const frame = chosen?.kind === "frame" ? doc.frames.find((f) => f.id === chosen.id) : undefined;
  const element =
    chosen?.kind === "element" ? doc.elements.find((e) => e.id === chosen.id) : undefined;
  return (
    <section className="composer-section">
      <header>
        <h2>
          {layer
            ? layer.name || t.layers
            : frame
              ? t.mapRoles[frame.role]
              : element
                ? t.elementKinds[element.kind]
                : t.page}
        </h2>
      </header>
      {layer ? (
        <LayerSettings
          key={layer.id}
          omitted={Object.values(pictures).reduce(
            (sum, p) => sum + (p.omitted?.[layer.id] ?? 0),
            0,
          )}
          doc={doc}
          layer={layer}
          onChange={onChange}
        />
      ) : frame ? (
        <FrameSettings
          key={frame.id}
          onChoose={onChoose}
          doc={doc}
          frame={frame}
          picture={pictures[frame.id]}
          onChange={onChange}
        />
      ) : element ? (
        <ElementSettings
          key={element.id}
          uid={uid}
          doc={doc}
          element={element}
          onChange={onChange}
          onRemove={() => {
            onChange(removeElement(doc, element.id));
            onChoose(null);
          }}
        />
      ) : (
        <PageSettings doc={doc} onChange={onChange} />
      )}
      {!chosen && <p className="quiet">{t.nothingChosen}</p>}
    </section>
  );
}

function Field({ label, children }: { label: string; children: (id: string) => ReactNode }) {
  const id = useId();
  return (
    <div className="field">
      <label htmlFor={id}>{label}</label>
      {children(id)}
    </div>
  );
}

/** A number that is only taken when it makes sense, so typing "1" on the way to "12" is fine. */
function NumberField({
  label,
  value,
  min,
  max,
  step = 1,
  onChange,
}: {
  label: string;
  value: number | null;
  min: number;
  max: number;
  step?: number;
  onChange: (value: number) => void;
}) {
  const [draft, setDraft] = useState(String(value ?? ""));
  useEffect(
    () =>
      setDraft(
        value === null
          ? ""
          : String(min < 0.0001 && min > 0 ? value : Math.round(value * 100) / 100),
      ),
    [value, min],
  );
  return (
    <Field label={label}>
      {(id) => (
        <input
          id={id}
          type="number"
          min={min}
          max={max}
          step={step}
          placeholder={t.autoLength}
          value={draft}
          onChange={(event) => {
            setDraft(event.target.value);
            const number = Number(event.target.value);
            if (event.target.value !== "" && number >= min && number <= max) onChange(number);
          }}
        />
      )}
    </Field>
  );
}

function PageSettings({
  doc,
  onChange,
}: {
  doc: MapDocument;
  onChange: (doc: MapDocument) => void;
}) {
  const { width, height, margin } = doc.page;
  const name = sizeName(width, height);
  const makeTemplate = useMutation({
    mutationFn: async (preset: components["schemas"]["TemplateRequest"]["preset"]) =>
      (await unwrap(
        api.POST("/api/maps/template", { body: { document: doc, preset } }),
      )) as MapDocument,
    onSuccess: onChange,
  });
  const lying = isLandscape(doc);
  const [custom, setCustom] = useState(false);
  const [enlarge, setEnlarge] = useState(false);
  return (
    <div className="settings-fields">
      <Field label={t.template}>
        {(id) => (
          <select
            id={id}
            disabled={makeTemplate.isPending}
            value=""
            onChange={(event) =>
              makeTemplate.mutate(event.target.value as keyof typeof t.templates)
            }
          >
            <option value="" disabled>
              {t.applyTemplate}
            </option>
            {Object.entries(t.templates).map(([key, label]) => (
              <option key={key} value={key}>
                {label}
              </option>
            ))}
          </select>
        )}
      </Field>
      {makeTemplate.error && <p role="alert">{makeTemplate.error.message}</p>}
      <p className="quiet">{t.templateHint}</p>
      <Personal doc={doc} change={onChange} />
      <Field label={t.size}>
        {(id) => (
          <select
            id={id}
            value={custom ? "" : (name ?? "")}
            onChange={(event) => {
              const size = SIZES.find((one) => one.name === event.target.value);
              setCustom(!size);
              if (!size) return;
              const [w, h] =
                lying && size.width < size.height
                  ? [size.height, size.width]
                  : [size.width, size.height];
              onChange(resize(doc, w, h, enlarge));
            }}
          >
            {SIZES.map((size) => (
              <option key={size.name} value={size.name}>
                {size.name} ({size.width} × {size.height} mm)
              </option>
            ))}
            <option value="">{t.ownSize}</option>
          </select>
        )}
      </Field>
      <fieldset className="segments">
        <legend className="hidden">{t.size}</legend>
        {[false, true].map((wanted) => (
          <button
            key={String(wanted)}
            type="button"
            className="toggle"
            aria-pressed={lying === wanted}
            onClick={() => lying !== wanted && onChange(turn(doc))}
          >
            {wanted ? t.lying : t.upright}
          </button>
        ))}
      </fieldset>
      <button
        type="button"
        className="toggle"
        aria-pressed={enlarge}
        onClick={() => setEnlarge(!enlarge)}
      >
        {t.enlarge}
      </button>
      {(custom || name === null) && (
        <>
          <NumberField
            label={t.width}
            value={width}
            min={10}
            max={2000}
            onChange={(value) => onChange(resize(doc, value, height, enlarge))}
          />
          <NumberField
            label={t.height}
            value={height}
            min={10}
            max={2000}
            onChange={(value) => onChange(resize(doc, width, value, enlarge))}
          />
        </>
      )}
      <NumberField
        label={t.margin}
        value={margin}
        min={0}
        max={Math.min(200, Math.min(width, height) / 2 - 1)}
        onChange={(value) => onChange(resize(doc, width, height, false, value))}
      />
      <Field label={t.font}>
        {(id) => (
          <select
            id={id}
            value={doc.font}
            onChange={(event) =>
              onChange({ ...doc, font: event.target.value as MapDocument["font"] })
            }
          >
            {FONTS.map((font) => (
              <option key={font}>{font}</option>
            ))}
          </select>
        )}
      </Field>
    </div>
  );
}

function LayerSettings({
  omitted,
  doc,
  layer,
  onChange,
}: {
  doc: MapDocument;
  omitted: number;
  layer: Layer;
  onChange: (doc: MapDocument) => void;
}) {
  const targets = doc.layers.filter((l) => !l.locked && l.kind === layer.kind && l.id !== layer.id);
  const [copied, setCopied] = useState(false);
  const set = (change: Partial<Layer>) => onChange(changeLayer(doc, layer.id, change));
  return (
    <div className="settings-fields">
      <label className="check">
        <input
          type="checkbox"
          checked={layer.locked}
          onChange={(e) => set({ locked: e.target.checked })}
        />
        {t.lockLayer}
      </label>
      <fieldset disabled={layer.locked} className="settings-fields item-settings">
        <Field label={t.layerName}>
          {(id) => (
            <input
              id={id}
              value={layer.name}
              onChange={(event) =>
                onChange(changeLayer(doc, layer.id, { name: event.target.value }))
              }
            />
          )}
        </Field>
        <Field label={`${t.opacity}: ${Math.round(layer.opacity * 100)} %`}>
          {(id) => (
            <input
              id={id}
              type="range"
              min={0}
              max={100}
              value={Math.round(layer.opacity * 100)}
              onChange={(event) =>
                onChange(changeLayer(doc, layer.id, { opacity: Number(event.target.value) / 100 }))
              }
            />
          )}
        </Field>
        {"dataset" in layer && <Remember key={layer.id} layer={layer} />}
        {"dataset" in layer && <Qgis key={layer.id} layer={layer} set={set} />}
        {layer.kind === "vector" ? (
          <Vector layer={layer} omitted={omitted} change={(style) => set({ style })} />
        ) : layer.kind === "raster" ? (
          <Raster uid={layer.dataset} style={layer.style} change={(style) => set({ style })} />
        ) : layer.kind === "relief" ? (
          <small>{t.shadeHelp}</small>
        ) : (
          <Shape look={layer.style} change={(style) => set({ style })} />
        )}
        <details className="style-section">
          <summary>{t.styles.more}</summary>
          <Choice
            label={t.styles.inLegend}
            value={layer.in_legend}
            change={(in_legend) => set({ in_legend })}
          />
          <label className="check">
            <input
              type="checkbox"
              checked={layer.blend === "multiply"}
              onChange={(event) =>
                onChange(
                  changeLayer(doc, layer.id, {
                    blend: event.target.checked ? "multiply" : "normal",
                  }),
                )
              }
            />
            {t.blend}
          </label>
          {targets.length > 0 && (
            <Select
              label={t.styles.copy}
              value=""
              options={{
                "": t.styles.choose,
                ...Object.fromEntries(targets.map((l) => [l.id, l.name || l.id])),
              }}
              change={(id) => {
                if (id) {
                  onChange(copyStyle(doc, layer, id));
                  setCopied(true);
                }
              }}
            />
          )}
          {copied && <small role="status">{t.styles.copied}</small>}
        </details>
      </fieldset>
    </div>
  );
}

function FrameSettings({
  onChoose,
  doc,
  frame,
  picture,
  onChange,
}: {
  doc: MapDocument;
  frame: MapFrame;
  onChoose: Props["onChoose"];
  picture: FramePicture | undefined;
  onChange: (doc: MapDocument) => void;
}) {
  const fit = useFit();
  const [scaleText, setScaleText] = useState(groupedScale(frame.scale));
  const [code, setCode] = useState(frame.crs ?? "");
  useEffect(() => setScaleText(groupedScale(frame.scale)), [frame.scale]);
  useEffect(() => setCode(frame.crs ?? ""), [frame.crs]);
  const set = (change: Partial<MapFrame>) => onChange(changeFrame(doc, frame.id, change));
  const first = doc.frames.find((f) => f.role === "map");
  const inset = (role: "locator" | "detail") => {
    const next = addInset(doc, frame, role);
    onChange(next);
    const made = next.frames.at(-1);
    if (made) onChoose({ kind: "frame", id: made.id });
  };
  return (
    <div className="settings-fields">
      {frame.role !== "locator" && (
        <Notes key={frame.id} doc={doc} frame={frame} change={(notes) => set({ notes })} />
      )}
      {picture?.background_problem && <small role="status">{picture.background_problem}</small>}
      {frame.role !== "locator" && (
        <Basemap
          frame={frame}
          set={set}
          shade={
            doc.layers.length < 30 && !doc.layers.some((l) => l.kind === "relief")
              ? () => onChange(addRelief(doc))
              : undefined
          }
        />
      )}
      {frame.role === "map" && (
        <>
          <Field label={t.panelLetter}>
            {(id) => (
              <input
                id={id}
                value={frame.letter}
                maxLength={8}
                onChange={(e) => set({ letter: e.target.value })}
              />
            )}
          </Field>
          {first && frame.id !== first.id && (
            <label className="check">
              <input
                type="checkbox"
                checked={!!frame.linked_to}
                onChange={(e) => set({ linked_to: e.target.checked ? first.id : null })}
              />
              {t.linked}
            </label>
          )}
        </>
      )}
      {frame.role !== "locator" && doc.frames.some((f) => f !== frame && f.role !== "locator") && (
        <details open>
          <summary>{t.inMap}</summary>
          {doc.layers.map((layer) => (
            <label key={layer.id} className="check">
              <input
                type="checkbox"
                disabled={!layer.visible || layer.locked}
                checked={layer.visible && !frame.hidden_layers.includes(layer.id)}
                onChange={(e) =>
                  set({
                    hidden_layers: e.target.checked
                      ? frame.hidden_layers.filter((id) => id !== layer.id)
                      : [...frame.hidden_layers, layer.id],
                  })
                }
              />
              {layer.name}
            </label>
          ))}
        </details>
      )}
      {frame.role === "map" ? (
        <span className="actions">
          <button
            className="plain"
            type="button"
            disabled={doc.frames.length >= 6}
            onClick={() => inset("locator")}
          >
            {t.addLocator}
          </button>
          <button
            className="plain"
            type="button"
            disabled={doc.frames.length >= 6}
            onClick={() => inset("detail")}
          >
            {t.addDetail}
          </button>
        </span>
      ) : (
        <button
          className="plain"
          type="button"
          disabled={frame.locked}
          onClick={() => {
            onChange(removeInset(doc, frame.id));
            onChoose(null);
          }}
        >
          {t.removeInset}
        </button>
      )}
      {frame.role === "locator" ? (
        <Field label={t.locatorArea}>
          {(id) => (
            <select
              id={id}
              value={frame.scope}
              onChange={(e) => set({ scope: e.target.value as MapFrame["scope"] })}
            >
              {Object.entries(t.scopes).map(([v, label]) => (
                <option key={v} value={v}>
                  {label}
                </option>
              ))}
            </select>
          )}
        </Field>
      ) : (
        <>
          <label className="check">
            <input
              type="checkbox"
              checked={frame.lock_scale}
              onChange={(e) => set({ lock_scale: e.target.checked })}
            />
            {t.lockScale}
          </label>
          <label className="check">
            <input
              type="checkbox"
              checked={frame.lock_centre}
              onChange={(e) => set({ lock_centre: e.target.checked })}
            />
            {t.lockCentre}
          </label>
          <Field label={t.scale}>
            {(id) => (
              <span className="scale-field">
                <span aria-hidden="true">1 :</span>
                <input
                  id={id}
                  list={`${id}-round`}
                  disabled={frame.lock_scale}
                  value={scaleText}
                  placeholder={t.scaleHint}
                  onChange={(event) => setScaleText(event.target.value)}
                  onBlur={() => {
                    const scale = readScale(scaleText);
                    if (scale) set({ scale });
                    else setScaleText(groupedScale(frame.scale));
                  }}
                  onKeyDown={(event) => event.key === "Enter" && event.currentTarget.blur()}
                />
                <datalist id={`${id}-round`}>
                  {SCALES.map((scale) => (
                    <option key={scale} value={groupedScale(scale)} />
                  ))}
                </datalist>
              </span>
            )}
          </Field>
          <span className="actions">
            <button
              type="button"
              className="icon-button"
              disabled={frame.lock_scale}
              aria-label={t.closer}
              title={t.closer}
              onClick={() => set({ scale: zoomed(frame.scale, true) })}
            >
              <Plus size={15} />
            </button>
            <button
              type="button"
              className="icon-button"
              disabled={frame.lock_scale}
              aria-label={t.farther}
              title={t.farther}
              onClick={() => set({ scale: zoomed(frame.scale, false) })}
            >
              <Minus size={15} />
            </button>
            <button
              type="button"
              className="plain"
              disabled={
                frame.lock_centre || frame.lock_scale || fit.isPending || doc.layers.length === 0
              }
              onClick={() =>
                fit.mutate(
                  { document: doc, frame: frame.id },
                  {
                    onSuccess: (found) =>
                      set({ centre: found.centre as [number, number], scale: found.scale }),
                  },
                )
              }
            >
              <Crosshair size={14} /> {t.fit}
            </button>
          </span>
          {fit.error && <p className="bad">{fit.error.message}</p>}
          <Field label={t.system}>
            {(id) => (
              <input
                id={id}
                value={code}
                placeholder={t.ownSystem}
                onChange={(event) => setCode(event.target.value)}
                onBlur={() => {
                  const clean = code.trim().toUpperCase();
                  if (clean === "") set({ crs: null });
                  else if (/^[A-Z]+:\d+$/.test(clean)) set({ crs: clean });
                  else setCode(frame.crs ?? "");
                }}
              />
            )}
          </Field>
          <p className="quiet">
            {frame.crs ? picture?.crs_name : `${t.automatic}: ${picture?.crs_name ?? "…"}`}
          </p>
        </>
      )}
      <label className="check">
        <input
          type="checkbox"
          checked={frame.border !== null}
          onChange={(event) =>
            set({
              border: event.target.checked
                ? {
                    colour: "#1b2530",
                    width: 0.3,
                    dash: "solid",
                    casing: null,
                    casing_width: 0.25,
                  }
                : null,
            })
          }
        />
        {t.border}
      </label>
      <label className="check">
        <input
          type="checkbox"
          checked={!!frame.grid}
          onChange={(e) =>
            set({
              grid: e.target.checked
                ? {
                    units: "degrees",
                    style: "ticks",
                    labels: true,
                    interval: null,
                    colour: "#1b2530",
                  }
                : null,
            })
          }
        />
        {t.grid}
      </label>
      {frame.grid && <GridSettings value={frame.grid} onChange={(grid) => set({ grid })} />}
      <Position
        item={frame}
        update={(box, locked) =>
          set({
            box: {
              ...box,
              width: box.width ?? frame.box.width,
              height: box.height ?? frame.box.height,
            },
            locked,
          })
        }
      />
    </div>
  );
}

function ElementSettings({
  uid,
  doc,
  element,
  onChange,
  onRemove,
}: {
  doc: MapDocument;
  uid: string;
  element: Element;
  onChange: (doc: MapDocument) => void;
  onRemove: () => void;
}) {
  const set = (change: Partial<Element>) => onChange(changeElement(doc, element.id, change));
  const box = element.box;
  const upload = useMutation({
    mutationFn: async (file: File) => {
      if (file.size > 5000000) throw new Error(t.tooLarge);
      const response = await fetch(`/api/maps/${uid}/pictures`, {
        method: "POST",
        body: file,
        headers: { "Content-Type": "application/octet-stream" },
      });
      const body = await response.json();
      if (!response.ok) throw new Error(explain(body));
      return body.picture as number;
    },
    onSuccess: (picture) => set({ picture }),
  });
  return (
    <div className="settings-fields">
      {element.kind === "logo" && (
        <>
          <Field label={t.pickLogo}>
            {(id) => (
              <input
                id={id}
                type="file"
                accept="image/png,image/jpeg"
                disabled={upload.isPending}
                onChange={(event) => {
                  const file = event.target.files?.[0];
                  if (file) upload.mutate(file);
                }}
              />
            )}
          </Field>
          {upload.error && <p role="alert">{upload.error.message}</p>}
          {upload.isPending && <p role="status">{t.drawing}</p>}
        </>
      )}
      <label className="check">
        <input
          type="checkbox"
          checked={element.panel}
          onChange={(e) => set({ panel: e.target.checked })}
        />
        {t.whiteBox}
      </label>
      {"frame" in element && doc.frames.length > 1 && (
        <Field label={t.forMap}>
          {(id) => (
            <select
              id={id}
              value={element.frame ?? doc.frames[0]?.id}
              onChange={(e) => set({ frame: e.target.value })}
            >
              {doc.frames.map((f) => (
                <option key={f.id} value={f.id}>
                  {t.mapRoles[f.role]} {f.letter}
                </option>
              ))}
            </select>
          )}
        </Field>
      )}
      {"text" in element && (
        <>
          <Field label={t.text}>
            {(id) => (
              <textarea
                id={id}
                rows={2}
                maxLength={5000}
                value={element.text}
                onChange={(event) => set({ text: event.target.value })}
              />
            )}
          </Field>
          <p className="quiet">{t.placeholders}</p>
          <Field label={t.alignText}>
            {(id) => (
              <select
                id={id}
                value={element.align}
                onChange={(e) => set({ align: e.target.value as typeof element.align })}
              >
                {(["left", "middle", "right"] as const).map((v) => (
                  <option key={v} value={v}>
                    {t.anchors[v]}
                  </option>
                ))}
              </select>
            )}
          </Field>
          <label className="check">
            <input
              type="checkbox"
              checked={element.bold}
              onChange={(event) => set({ bold: event.target.checked })}
            />
            {t.bold}
          </label>
          <label className="check">
            <input
              type="checkbox"
              checked={element.italic}
              onChange={(event) => set({ italic: event.target.checked })}
            />
            {t.italic}
          </label>
        </>
      )}
      {element.kind === "legend" && <LegendSettings doc={doc} element={element} change={set} />}
      {"size" in element && (
        <NumberField
          label={t.textSize}
          value={element.size}
          min={element.kind === "credits" ? 5 : 4}
          max={72}
          onChange={(size) => set({ size })}
        />
      )}
      {element.kind === "north_arrow" && (
        <NumberField
          label={t.arrowSize}
          value={box.height ?? 12}
          min={5}
          max={60}
          onChange={(height) => set({ box: { ...box, height } })}
        />
      )}
      <Position item={element} update={(box, locked) => set({ box, locked })} />
      <p className="quiet">{t.moveHint}</p>
      <button type="button" className="plain" disabled={element.locked} onClick={onRemove}>
        <Trash2 size={14} /> {t.removeElement}
      </button>
    </div>
  );
}

function Position({
  item,
  update,
}: {
  item: MapFrame | Element;
  update: (box: Element["box"], locked: boolean) => void;
}) {
  const box = item.box;
  const set = (next: Element["box"]) => update(next, item.locked);
  return (
    <>
      <label className="check">
        <input
          type="checkbox"
          checked={item.locked}
          onChange={(e) => update(box, e.target.checked)}
        />
        {t.lockPosition}
      </label>
      <fieldset disabled={item.locked} className="settings-fields item-settings">
        <Field label={t.position}>
          {(id) => (
            <select
              id={id}
              value={box.anchor}
              onChange={(event) =>
                set({ ...box, anchor: event.target.value as Anchor, dx: 0, dy: 0 })
              }
            >
              {ANCHORS.map((anchor) => (
                <option key={anchor} value={anchor}>
                  {t.anchors[anchor]}
                </option>
              ))}
            </select>
          )}
        </Field>
        <NumberField
          label={t.across}
          value={box.dx}
          min={-2000}
          max={2000}
          step={0.5}
          onChange={(dx) => set({ ...box, dx })}
        />
        <NumberField
          label={t.downwards}
          value={box.dy}
          min={-2000}
          max={2000}
          step={0.5}
          onChange={(dy) => set({ ...box, dy })}
        />
        <NumberField
          label={t.width}
          value={box.width}
          min={1}
          max={2000}
          step={0.5}
          onChange={(width) => set({ ...box, width })}
        />
        <NumberField
          label={t.height}
          value={box.height}
          min={1}
          max={2000}
          step={0.5}
          onChange={(height) => set({ ...box, height })}
        />
        {"kind" in item && (
          <button
            type="button"
            className="plain"
            onClick={() => set({ ...box, width: null, height: null })}
          >
            {t.autoSize}
          </button>
        )}
      </fieldset>
      <p className="quiet">{t.positionHelp}</p>
    </>
  );
}

type Grid = NonNullable<MapFrame["grid"]>;
function GridSettings({ value, onChange }: { value: Grid; onChange: (value: Grid) => void }) {
  return (
    <>
      <Field label={t.gridUnits}>
        {(id) => (
          <select
            id={id}
            value={value.units}
            onChange={(e) =>
              onChange({ ...value, units: e.target.value as Grid["units"], interval: null })
            }
          >
            {Object.entries(t.gridUnitNames).map(([v, label]) => (
              <option key={v} value={v}>
                {label}
              </option>
            ))}
          </select>
        )}
      </Field>
      <Field label={t.gridStyle}>
        {(id) => (
          <select
            id={id}
            value={value.style}
            onChange={(e) => onChange({ ...value, style: e.target.value as Grid["style"] })}
          >
            {Object.entries(t.gridStyles).map(([v, label]) => (
              <option key={v} value={v}>
                {label}
              </option>
            ))}
          </select>
        )}
      </Field>
      <Field label={t.gridColour}>
        {(id) => (
          <input
            type="color"
            id={id}
            value={value.colour}
            onChange={(e) => onChange({ ...value, colour: e.target.value })}
          />
        )}
      </Field>
      <label className="check">
        <input
          type="checkbox"
          checked={value.labels}
          onChange={(e) => onChange({ ...value, labels: e.target.checked })}
        />
        {t.gridLabels}
      </label>
      <NumberField
        label={t.gridStep}
        min={0.00000001}
        max={1e8}
        step={value.units === "degrees" ? 0.01 : 100}
        value={value.interval}
        onChange={(interval) => onChange({ ...value, interval })}
      />
      <button
        type="button"
        className="plain"
        onClick={() => onChange({ ...value, interval: null })}
      >
        {t.gridAuto}
      </button>
    </>
  );
}
