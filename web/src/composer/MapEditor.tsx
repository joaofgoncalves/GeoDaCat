import { useQueryClient } from "@tanstack/react-query";
import {
  ArrowDown,
  ArrowLeft,
  ArrowUp,
  Download,
  Eye,
  EyeOff,
  FolderInput,
  LockKeyhole,
  Plus,
  Redo2,
  Trash2,
  Undo2,
} from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import { Group, Panel, Separator, useDefaultLayout } from "react-resizable-panels";
import { api, type Selection, unwrap } from "../api/client";
import { en } from "../i18n/en";
import { useAccess } from "../network/access";
import { ChooseProject } from "../organise/ChooseProject";
import { useMoveMaps, useProjects } from "../organise/queries";
import { useNarrow } from "../shell/useNarrow";
import { useAppState } from "../state/state";
import { AddLayerDialog } from "./AddLayerDialog";
import { ComposerBar } from "./ComposerBar";
import {
  addElement,
  changeLayer,
  type Element,
  type Layer,
  type MapDocument,
  moveLayer,
  moveLayerTo,
  removeLayer,
  swatchOf,
  withCredits,
} from "./document";
import { ExportMapDialog } from "./ExportMapDialog";
import { begin, did, type History, redo, undo } from "./history";
import { PageView } from "./PageView";
import { type FramePicture, type OpenedMap, saveMap, useMapChange, useOpenedMap } from "./queries";
import { rebase } from "./rebase";
import { Settings } from "./Settings";

const t = en.composer;
const QUIET = 1000; // milliseconds after the last change, then it is saved

export type Chosen = { kind: "layer" | "frame" | "element"; id: string; group?: string[] } | null;

export function MapEditor({ uid }: { uid: string }) {
  const opened = useOpenedMap(uid);
  const [, dispatch] = useAppState();
  if (opened.error)
    return (
      <main className="composer">
        <p className="bad pad" role="alert">
          {opened.error.message}
        </p>
        <button type="button" onClick={() => dispatch({ do: "workspace", workspace: "maps" })}>
          {t.back}
        </button>
      </main>
    );
  if (!opened.data) return <main className="composer" aria-busy="true" />;
  return <Editor opened={opened.data} />;
}

function Editor({ opened }: { opened: OpenedMap }) {
  const stacked = useNarrow();
  const layoutKey = stacked ? "geodacat.mapRows" : "geodacat.mapColumns";
  const sizes = useDefaultLayout({
    id: layoutKey,
    storage: localStorage,
    onlySaveAfterUserInteractions: true,
    debounceSaveMs: 0,
  });
  const { uid } = opened;
  const [, dispatch] = useAppState();
  const client = useQueryClient();
  const { may_change } = useAccess();
  const [history, setHistory] = useState<History<MapDocument>>(() => begin(opened.document));
  const doc = history.present;
  const [chosen, setChosen] = useState<Chosen>(null);
  const [status, setStatus] = useState<"saved" | "saving" | "unsaved">("saved");
  const [pictures, setPictures] = useState<Record<string, FramePicture>>({});
  const [adding, setAdding] = useState(false);
  const [exporting, setExporting] = useState(false);
  const revision = useRef(opened.revision);
  const saved = useRef(opened.document);
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);

  // Bound to the version it was made from, because some changes wait for an answer of the server.
  const change = useCallback(
    (next: MapDocument) =>
      setHistory((old) => did(old, withCredits(rebase(doc, next, old.present), old.present))),
    [doc],
  );

  const saveNow = useCallback(
    async (wanted: MapDocument) => {
      if (timer.current) clearTimeout(timer.current);
      timer.current = null;
      if (wanted === saved.current) return;
      setStatus("saving");
      try {
        const done = await saveMap(uid, revision.current, wanted);
        revision.current = done.revision;
        saved.current = wanted;
        setStatus("saved");
      } catch (error) {
        setStatus("unsaved");
        dispatch({
          do: "notify",
          text: error instanceof Error ? error.message : t.unsaved,
          bad: true,
        });
        // Most likely another window saved first. Its version is shown from now on.
        const fresh = (await client.fetchQuery({
          queryKey: ["maps", uid],
          queryFn: () => unwrap(api.GET("/api/maps/{uid}", { params: { path: { uid } } })),
        })) as OpenedMap;
        revision.current = fresh.revision;
        saved.current = fresh.document;
        setHistory(begin(fresh.document));
        setStatus("saved");
      }
    },
    [uid, dispatch, client],
  );

  // Saves by itself, a moment after the last change.
  useEffect(() => {
    if (timer.current) clearTimeout(timer.current);
    if (doc === saved.current || !may_change) {
      setStatus("saved");
      return;
    }
    setStatus("unsaved");
    timer.current = setTimeout(() => void saveNow(doc), QUIET);
  }, [doc, saveNow, may_change]);

  // Layers added from the list of datasets while the map was open elsewhere.
  useEffect(() => {
    if (opened.revision > revision.current) {
      revision.current = opened.revision;
      saved.current = opened.document;
      setHistory((old) => did(old, opened.document));
    }
  }, [opened]);

  useEffect(() => {
    const keys = (event: KeyboardEvent) => {
      const target = event.target as HTMLElement;
      if (["INPUT", "TEXTAREA", "SELECT"].includes(target.tagName) || !event.ctrlKey) return;
      const key = event.key.toLowerCase();
      if (key === "z" && !event.shiftKey) setHistory(undo);
      else if (key === "y" || (key === "z" && event.shiftKey)) setHistory(redo);
      else return;
      event.preventDefault();
    };
    window.addEventListener("keydown", keys);
    return () => window.removeEventListener("keydown", keys);
  }, []);

  const addLayers = async (what: Selection) => {
    await saveNow(doc);
    try {
      const done = await unwrap(
        api.POST("/api/maps/{uid}/layers", {
          params: { path: { uid } },
          body: { what, revision: revision.current },
        }),
      );
      const fresh = (await unwrap(
        api.GET("/api/maps/{uid}", { params: { path: { uid } } }),
      )) as OpenedMap;
      revision.current = done.revision;
      saved.current = fresh.document;
      change(fresh.document);
    } catch (error) {
      dispatch({ do: "notify", text: error instanceof Error ? error.message : "", bad: true });
    }
  };

  const problems: Record<string, string> = {};
  const partial = new Set<string>();
  for (const picture of Object.values(pictures)) {
    for (const one of picture.problems) problems[one.layer] = one.problem;
    for (const id of picture.partial) partial.add(id);
  }
  for (const used of opened.datasets) {
    const text = t.states[used.state];
    if (!text) continue;
    for (const layer of doc.layers)
      if ("dataset" in layer && layer.dataset === used.uid) problems[layer.id] = text;
  }
  const onPicture = useCallback(
    (frame: string, picture: FramePicture) =>
      setPictures((old) => (old[frame] === picture ? old : { ...old, [frame]: picture })),
    [],
  );

  return (
    <main className="composer">
      <ComposerBar>
        <button
          type="button"
          className="plain"
          onClick={async () => {
            await saveNow(doc);
            dispatch({ do: "workspace", workspace: "maps" });
          }}
        >
          <ArrowLeft size={15} /> {t.back}
        </button>
        <MapName uid={uid} name={opened.name} mayChange={may_change} />
        <InProject uid={uid} project={opened.project} mayChange={may_change} />
        <span className="spacer" />
        <button
          type="button"
          className="icon-button"
          aria-label={t.undo}
          title={`${t.undo} (Ctrl+Z)`}
          disabled={history.past.length === 0}
          onClick={() => setHistory(undo)}
        >
          <Undo2 size={16} />
        </button>
        <button
          type="button"
          className="icon-button"
          aria-label={t.redo}
          title={`${t.redo} (Ctrl+Y)`}
          disabled={history.future.length === 0}
          onClick={() => setHistory(redo)}
        >
          <Redo2 size={16} />
        </button>
        <span className="quiet save-state" role="status">
          {t[status]}
        </span>
        <button
          type="button"
          onClick={async () => {
            await saveNow(doc);
            setExporting(true);
          }}
        >
          <Download size={15} /> {t.export}
        </button>
      </ComposerBar>
      <Group
        key={layoutKey}
        {...sizes}
        orientation={stacked ? "vertical" : "horizontal"}
        className="composer-body"
      >
        <Panel
          id="map-layers"
          defaultSize={stacked ? "26%" : 300}
          minSize={stacked ? "16%" : 240}
          maxSize="42%"
          groupResizeBehavior={stacked ? "preserve-relative-size" : "preserve-pixel-size"}
        >
          <aside className="composer-side" aria-label={t.layers}>
            <LayerList
              doc={doc}
              chosen={chosen}
              problems={problems}
              partial={partial}
              onChoose={setChosen}
              onChange={change}
              onAdd={may_change ? () => setAdding(true) : undefined}
            />
            <ElementList
              doc={doc}
              chosen={chosen}
              onChoose={setChosen}
              onChange={may_change ? change : undefined}
            />
          </aside>
        </Panel>
        <Separator className="composer-divider" aria-label={t.resizeLayers} title={t.dragPanel} />
        <Panel id="map-sheet" minSize={stacked ? "28%" : 280}>
          <PageView
            uid={uid}
            name={opened.name}
            doc={doc}
            chosen={chosen}
            onChoose={setChosen}
            onChange={change}
            onPicture={onPicture}
          />
        </Panel>
        <Separator className="composer-divider" aria-label={t.resizeSettings} title={t.dragPanel} />
        <Panel
          id="map-settings"
          defaultSize={stacked ? "30%" : 320}
          minSize={stacked ? "16%" : 268}
          maxSize="45%"
          groupResizeBehavior={stacked ? "preserve-relative-size" : "preserve-pixel-size"}
        >
          <aside className="composer-side settings" aria-label={t.settings}>
            <Settings
              uid={uid}
              doc={doc}
              chosen={chosen}
              pictures={pictures}
              onChange={change}
              onChoose={setChosen}
            />
          </aside>
        </Panel>
      </Group>
      {adding && (
        <AddLayerDialog
          onAdd={(what) => {
            setAdding(false);
            void addLayers(what);
          }}
          onClose={() => setAdding(false)}
        />
      )}
      {exporting && (
        <ExportMapDialog
          onChoose={setChosen}
          doc={doc}
          uid={uid}
          name={opened.name}
          onClose={() => setExporting(false)}
        />
      )}
    </main>
  );
}

function MapName({ uid, name, mayChange }: { uid: string; name: string; mayChange: boolean }) {
  const [draft, setDraft] = useState(name);
  const change = useMapChange();
  useEffect(() => setDraft(name), [name]);
  const done = () => {
    if (draft.trim() && draft.trim() !== name) change.mutate({ uid, rename: draft.trim() });
    else setDraft(name);
  };
  return (
    <input
      className="map-name"
      aria-label={t.name}
      value={draft}
      readOnly={!mayChange}
      onChange={(event) => setDraft(event.target.value)}
      onBlur={done}
      onKeyDown={(event) => event.key === "Enter" && event.currentTarget.blur()}
    />
  );
}

/** The project that the map lies in, and the way to put it into one. */
function InProject({
  uid,
  project,
  mayChange,
}: {
  uid: string;
  project: number | null;
  mayChange: boolean;
}) {
  const projects = useProjects().data;
  const move = useMoveMaps();
  const name = projects?.find((one) => one.id === project)?.name;
  if (!mayChange) return name ? <span className="quiet in-project">{name}</span> : null;
  return (
    <ChooseProject
      className="plain in-project"
      count="maps"
      side="bottom"
      current={project}
      onChoose={(wanted) => move.mutate({ maps: [uid], project: wanted })}
    >
      <FolderInput size={15} aria-hidden="true" />
      <span className="name">{name ?? en.maps.addToProject}</span>
    </ChooseProject>
  );
}

interface ListProps {
  doc: MapDocument;
  chosen: Chosen;
  onChoose: (chosen: Chosen) => void;
}

const layerName = (layer: Layer) => layer.name || layer.id;

function LayerList({
  doc,
  chosen,
  problems,
  partial,
  onChoose,
  onChange,
  onAdd,
}: ListProps & {
  problems: Record<string, string>;
  partial: Set<string>;
  onChange: (doc: MapDocument) => void;
  onAdd?: () => void;
}) {
  const [dragged, setDragged] = useState<string | null>(null);
  const [over, setOver] = useState<number | null>(null);
  const from = doc.layers.findIndex((layer) => layer.id === dragged);
  const drop = () => {
    if (dragged !== null && over !== null) onChange(moveLayerTo(doc, dragged, over));
    setDragged(null);
    setOver(null);
  };
  return (
    <section className="composer-section">
      <header>
        <h2>{t.layers}</h2>
        {onAdd && (
          <button type="button" className="plain" onClick={onAdd}>
            <Plus size={14} /> {t.addLayer}
          </button>
        )}
      </header>
      {doc.layers.length === 0 && <p className="quiet">{t.noLayers}</p>}
      <ul className="layer-list">
        {doc.layers.map((layer, index) => {
          const name = layerName(layer);
          const isChosen = chosen?.kind === "layer" && chosen.id === layer.id;
          return (
            <li
              key={layer.id}
              className={[
                isChosen && "chosen",
                dragged === layer.id && "dragged",
                over === index && from !== index && (from < index ? "drop-below" : "drop-above"),
              ]
                .filter(Boolean)
                .join(" ")}
              draggable={!layer.locked && doc.layers.length > 1}
              onDragStart={(event) => {
                event.dataTransfer.effectAllowed = "move";
                event.dataTransfer.setData("text/plain", name);
                setDragged(layer.id);
              }}
              onDragOver={(event) => {
                if (dragged === null) return;
                event.preventDefault();
                event.dataTransfer.dropEffect = "move";
                if (over !== index) setOver(index);
              }}
              onDrop={(event) => {
                event.preventDefault();
                drop();
              }}
              onDragEnd={() => {
                setDragged(null);
                setOver(null);
              }}
            >
              <span className="layer-row">
                <button
                  type="button"
                  className="icon-button"
                  disabled={layer.locked}
                  aria-label={t.show(name)}
                  aria-pressed={layer.visible}
                  title={t.visible}
                  onClick={() => onChange(changeLayer(doc, layer.id, { visible: !layer.visible }))}
                >
                  {layer.visible ? <Eye size={14} /> : <EyeOff size={14} />}
                </button>
                <button
                  type="button"
                  className="layer-name"
                  title={name}
                  aria-pressed={isChosen}
                  onClick={() => onChoose({ kind: "layer", id: layer.id })}
                  onKeyDown={(event) => {
                    if (!event.altKey || !["ArrowUp", "ArrowDown"].includes(event.key)) return;
                    event.preventDefault();
                    onChange(moveLayer(doc, layer.id, event.key === "ArrowUp" ? -1 : 1));
                  }}
                >
                  <span
                    className={`swatch ${layer.kind}`}
                    aria-hidden="true"
                    style={{ background: swatchOf(layer) }}
                  />
                  <span className="name">{name}</span>
                  {layer.locked && <LockKeyhole size={13} aria-label={t.lockedLayer} />}
                </button>
                <span className="layer-actions">
                  <button
                    type="button"
                    className="icon-button"
                    aria-label={t.up(name)}
                    title={t.up(name)}
                    disabled={layer.locked || doc.layers[index - 1]?.locked || index === 0}
                    onClick={() => onChange(moveLayer(doc, layer.id, -1))}
                  >
                    <ArrowUp size={13} />
                  </button>
                  <button
                    type="button"
                    className="icon-button"
                    aria-label={t.down(name)}
                    title={t.down(name)}
                    disabled={
                      layer.locked ||
                      doc.layers[index + 1]?.locked ||
                      index === doc.layers.length - 1
                    }
                    onClick={() => onChange(moveLayer(doc, layer.id, 1))}
                  >
                    <ArrowDown size={13} />
                  </button>
                  <button
                    type="button"
                    className="icon-button"
                    disabled={layer.locked}
                    aria-label={t.removeLayer(name)}
                    title={t.removeLayer(name)}
                    onClick={() => onChange(removeLayer(doc, layer.id))}
                  >
                    <Trash2 size={13} />
                  </button>
                </span>
              </span>
              {problems[layer.id] && (
                <p className="bad layer-note" role="status">
                  {problems[layer.id]}
                </p>
              )}
              {partial.has(layer.id) && <p className="quiet layer-note">{t.partial}</p>}
            </li>
          );
        })}
      </ul>
    </section>
  );
}

export function selectItem(
  chosen: Chosen,
  kind: "element" | "frame",
  id: string,
  extend: boolean,
): Chosen {
  if (!extend || !chosen || chosen.kind === "layer") return { kind, id };
  const group = [...new Set([...(chosen.group ?? [chosen.id]), id])];
  return { kind, id, group };
}
const elementName = (element: Element) =>
  element.kind === "title" || element.kind === "text"
    ? element.text.split("\n")[0] || t.elementKinds[element.kind]
    : t.elementKinds[element.kind];

function ElementList({
  doc,
  chosen,
  onChoose,
  onChange,
}: ListProps & { onChange?: (doc: MapDocument) => void }) {
  return (
    <section className="composer-section">
      <header>
        <h2>{t.onPage}</h2>
        {onChange && (
          <select
            className="add-element"
            aria-label={t.addElement}
            value=""
            onChange={(event) => {
              const kind = event.target.value as Element["kind"];
              const next = addElement(doc, kind);
              onChange(next);
              const made = next.elements.at(-1);
              if (made && next !== doc) onChoose({ kind: "element", id: made.id });
            }}
          >
            <option value="">{t.addElement}…</option>
            {(Object.keys(t.elementKinds) as Element["kind"][]).map((kind) => (
              <option
                key={kind}
                value={kind}
                disabled={
                  doc.elements.length >= 60 ||
                  (kind === "credits" && doc.elements.some((e) => e.kind === "credits")) ||
                  (kind === "logo" && doc.elements.filter((e) => e.kind === "logo").length >= 8)
                }
              >
                {t.elementKinds[kind]}
              </option>
            ))}
          </select>
        )}
      </header>
      <ul className="layer-list">
        <li className={chosen === null ? "chosen" : undefined}>
          <button type="button" className="layer-name" onClick={() => onChoose(null)}>
            <span className="name">{t.page}</span>
          </button>
        </li>
        {doc.frames.map((frame) => (
          <li
            key={frame.id}
            className={
              chosen?.group?.includes(frame.id) || chosen?.id === frame.id ? "chosen" : undefined
            }
          >
            <button
              type="button"
              className="layer-name"
              onClick={(e) => onChoose(selectItem(chosen, "frame", frame.id, e.shiftKey))}
            >
              <span className="name">
                {t.mapRoles[frame.role]} {frame.letter}
              </span>
            </button>
          </li>
        ))}
        {doc.elements.map((element) => (
          <li
            key={element.id}
            className={
              chosen?.group?.includes(element.id) || chosen?.id === element.id
                ? "chosen"
                : undefined
            }
          >
            <button
              type="button"
              className="layer-name"
              onClick={(e) => onChoose(selectItem(chosen, "element", element.id, e.shiftKey))}
            >
              <span className="name">
                {t.elementKinds[element.kind]}
                {(element.kind === "title" || element.kind === "text") && (
                  <span className="quiet"> {elementName(element)}</span>
                )}
              </span>
            </button>
          </li>
        ))}
      </ul>
    </section>
  );
}
