import { useEffect, useRef, useState } from "react";
import { api, unwrap } from "../../api/client";
import { en } from "../../i18n/en";
import type { MapDocument, MapFrame } from "../document";

const t = en.composer.notes;
type Note = MapFrame["notes"][number];
type Point = Note["start"];
export function Notes({
  doc,
  frame,
  change,
}: {
  doc: MapDocument;
  frame: MapFrame;
  change: (notes: Note[]) => void;
}) {
  const { notes } = frame;
  const current = useRef(doc);
  useEffect(() => {
    current.current = doc;
  }, [doc]);
  const [kind, choose] = useState<Note["kind"]>("arrow");
  const [index, select] = useState(0);
  const selected = Math.min(index, notes.length - 1);
  const note = notes[selected];
  const [pick, setPick] = useState<"start" | "end" | null>(null);
  const [problem, setProblem] = useState(false);
  const [pending, busy] = useState(false);
  function patch(p: Partial<Note>) {
    change(notes.map((n, i) => (i === selected ? { ...n, ...p } : n)));
  }
  async function location(x: number, y: number): Promise<Point> {
    return (await unwrap(
      api.POST("/api/maps/draw/location", { body: { document: doc, frame: frame.id, x, y } }),
    )) as Point;
  }
  async function add() {
    busy(true);
    setProblem(false);
    try {
      const [start, end] = await Promise.all([location(0.4, 0.4), location(0.6, 0.6)]);
      if (current.current !== doc) return;
      select(notes.length);
      change([
        ...notes,
        {
          kind,
          start,
          end,
          text: kind === "text" ? t.note : "",
          size: 10,
          width: 0.6,
          colour: "#ad243c",
        },
      ]);
    } catch {
      setProblem(true);
    } finally {
      busy(false);
    }
  }
  useEffect(() => {
    if (!pick || frame.locked) return;
    const map = Array.from(document.querySelectorAll<HTMLElement>("[data-map-frame]")).find(
      (el) => el.dataset.mapFrame === frame.id,
    );
    if (!map) return;
    const target = map;
    function cancel(e: KeyboardEvent) {
      if (e.key === "Escape") setPick(null);
    }
    function place(e: PointerEvent) {
      e.preventDefault();
      e.stopPropagation();
      const r = target.getBoundingClientRect();
      setPick(null);
      setProblem(false);
      busy(true);
      location((e.clientX - r.left) / r.width, (e.clientY - r.top) / r.height)
        .then((p) => {
          if (current.current === doc) patch({ [pick as string]: p });
        })
        .catch(() => setProblem(true))
        .finally(() => busy(false));
    }
    target.style.cursor = "crosshair";
    target.addEventListener("pointerdown", place, true);
    window.addEventListener("keydown", cancel);
    return () => {
      target.style.cursor = "";
      target.removeEventListener("pointerdown", place, true);
      window.removeEventListener("keydown", cancel);
    };
  });
  return (
    <details
      onToggle={(e) => {
        if (!e.currentTarget.open) setPick(null);
      }}
    >
      <summary>{t.heading}</summary>
      <fieldset disabled={frame.locked || pending} className="settings-fields">
        <legend>{t.heading}</legend>
        <label>
          {t.shape}
          <select value={kind} onChange={(e) => choose(e.target.value as Note["kind"])}>
            {Object.entries(t.kinds).map(([v, label]) => (
              <option key={v} value={v}>
                {label}
              </option>
            ))}
          </select>
        </label>
        <button
          type="button"
          disabled={notes.length >= 100}
          onClick={() => {
            setPick(null);
            void add();
          }}
        >
          {t.add}
        </button>
        {problem && <p role="alert">{t.failed}</p>}
        {note && (
          <>
            <label>
              {t.edit}
              <select
                value={selected}
                onChange={(e) => {
                  setPick(null);
                  select(Number(e.target.value));
                }}
              >
                {notes.map((n, i) => (
                  <option key={String(i + 1)} value={i}>
                    {i + 1}. {t.kinds[n.kind]} {n.text}
                  </option>
                ))}
              </select>
            </label>
            {note.kind === "text" && (
              <label>
                {t.text}
                <input
                  value={note.text}
                  maxLength={200}
                  onChange={(e) => patch({ text: e.target.value })}
                />
              </label>
            )}
            <label>
              {t.colour}
              <input
                type="color"
                value={note.colour}
                onChange={(e) => patch({ colour: e.target.value })}
              />
            </label>
            {(["start", "end"] as const).map((key) => (
              <fieldset key={key}>
                <legend>{t[key]}</legend>
                <button
                  type="button"
                  aria-pressed={pick === key}
                  onClick={() => setPick(pick === key ? null : key)}
                >
                  {key === "start" ? t.first : t.last}
                </button>
                {([0, 1] as const).map((i) => (
                  <label key={i}>
                    {i === 0 ? t.longitude : t.latitude}
                    <input
                      type="number"
                      step="any"
                      key={note[key][i]}
                      defaultValue={Number(note[key][i].toFixed(8))}
                      min={i ? -90 : -180}
                      max={i ? 90 : 180}
                      required
                      onBlur={(e) => {
                        if (e.target.validity.valid && e.target.value !== e.target.defaultValue) {
                          const point: Point = [...note[key]];
                          point[i] = e.target.valueAsNumber;
                          patch({ [key]: point });
                        } else e.target.value = e.target.defaultValue;
                      }}
                    />
                  </label>
                ))}
              </fieldset>
            ))}
            {pick && <small role="status">{t.pick}</small>}
            <button
              type="button"
              onClick={() => {
                setPick(null);
                change(notes.filter((_, i) => i !== selected));
              }}
            >
              {t.remove}
            </button>
          </>
        )}
      </fieldset>
    </details>
  );
}
