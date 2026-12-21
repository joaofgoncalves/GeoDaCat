import { useMutation } from "@tanstack/react-query";
import { useState } from "react";
import { api, unwrap } from "../../api/client";
import { useRows } from "../../api/queries";
import { en } from "../../i18n/en";
import { type Classification, type Layer, recolour, type VectorStyle } from "../document";
import { Amount, Choice, Classes, Colour, PalettePicker, Select } from "./Controls";

const t = en.composer.styles;
type Line = VectorStyle["line"];
const outline: Line = {
  colour: "#1b2530",
  width: 0.25,
  dash: "solid",
  casing: null,
  casing_width: 0.25,
};
function Stroke({
  line,
  change,
  colour = true,
}: {
  line: Line;
  change: (line: Line) => void;
  colour?: boolean;
}) {
  const set = (patch: Partial<Line>) => change({ ...line, ...patch });
  return (
    <>
      {colour && (
        <Colour
          label={en.composer.colour}
          value={line.colour}
          change={(colour) => set({ colour })}
        />
      )}
      <Amount label={en.composer.lineWidth} value={line.width} change={(width) => set({ width })} />
      <Select
        label={t.dash}
        value={line.dash}
        options={t.dashes}
        change={(dash) => set({ dash })}
      />
      <Choice
        label={t.casing}
        value={line.casing !== null}
        change={(on) => set({ casing: on ? "#1b2530" : null })}
      />
      {line.casing && (
        <>
          <Colour label={t.casing} value={line.casing} change={(casing) => set({ casing })} />
          <Amount
            label={t.edge}
            value={line.casing_width}
            change={(casing_width) => set({ casing_width })}
          />
        </>
      )}
    </>
  );
}

type Fill = VectorStyle["area"] | VectorStyle["point"];
export function Shape<T extends Fill>({
  look,
  change,
  plain = true,
}: {
  look: T;
  change: (next: T) => void;
  plain?: boolean;
}) {
  const set = (patch: Partial<Fill>) => change({ ...look, ...patch });
  return (
    <>
      {plain && (
        <>
          <Choice
            label={t.paint}
            value={!!look.fill}
            change={(yes) => set({ fill: yes ? "#c9dcef" : null })}
          />
          {look.fill && (
            <Colour label={t.fill} value={look.fill} change={(fill) => set({ fill })} />
          )}
        </>
      )}
      {"shape" in look ? (
        <>
          <Select
            label={t.shape}
            value={look.shape}
            options={t.shapes}
            change={(shape) => set({ shape })}
          />
          <Amount label={t.pointSize} value={look.size} change={(size) => set({ size })} />
        </>
      ) : (
        <>
          <Select
            label={t.pattern}
            value={look.pattern}
            options={t.patterns}
            change={(pattern) => set({ pattern })}
          />
          {look.pattern !== "solid" && (
            <Colour
              label={t.patternColour}
              value={look.pattern_colour}
              change={(pattern_colour) => set({ pattern_colour })}
            />
          )}
        </>
      )}
      <Choice
        label={t.outline}
        value={!!look.outline}
        change={(on) => set({ outline: on ? outline : null })}
      />
      {look.outline && (
        <details className="style-section">
          <summary>{t.outline}</summary>
          <Stroke line={look.outline} change={(outline) => set({ outline })} />
        </details>
      )}
    </>
  );
}

type VectorLayer = Extract<Layer, { kind: "vector" }>;
export function Vector({
  layer,
  change,
  omitted,
}: {
  layer: VectorLayer;
  change: (style: VectorStyle) => void;
  omitted: number;
}) {
  const { style, dataset: uid, geometry } = layer;
  const { by, labels } = style;
  const set = (patch: Partial<VectorStyle>) => change({ ...style, ...patch });
  const rows = useRows(uid, { sort: null, text: "", descending: false }, 0, 0);
  const columns = rows.head?.columns ?? [];
  const names = Object.fromEntries(columns.map((c) => [c.name, c.alias || c.name]));
  const numeric = columns.filter((c) => c.kind === "number");
  const [failedMode, setFailedMode] = useState<"categories" | "steps" | null>(null);
  const [steps, setSteps] = useState(
    by && by.method !== "categories" ? Math.max(2, by.classes.length) : 5,
  );
  const classify = useMutation({
    mutationFn: async ({
      field,
      method,
      steps,
    }: {
      field: string;
      method: Classification["method"];
      steps: number;
    }) =>
      (await unwrap(
        api.GET("/api/maps/classify/{uid}", {
          params: { path: { uid }, query: { field, method, steps } },
        }),
      )) as Classification,
    onSuccess: (by) => {
      setFailedMode(null);
      set({ by });
    },
    onError: (_, request) => {
      if (!by) setFailedMode(request.method === "categories" ? "categories" : "steps");
    },
  });
  const mode = by
    ? by.method === "categories"
      ? "categories"
      : "steps"
    : (failedMode ?? "single");
  const options =
    mode === "steps"
      ? Object.fromEntries(numeric.map((c) => [c.name, names[c.name] ?? c.name]))
      : names;
  const classes = by ? [...by.classes, ...(by.other ? [by.other] : [])] : [];
  return (
    <>
      <fieldset className="style-group" disabled={classify.isPending}>
        <Select
          label={t.colourBy}
          value={mode}
          options={
            {
              single: t.single,
              ...(columns.length ? { categories: t.categories } : {}),
              ...(numeric.length ? { steps: t.steps } : {}),
            } as Record<typeof mode, string>
          }
          change={(next) => {
            if (next === "single") {
              setFailedMode(null);
              classify.reset();
              set({ by: null });
              return;
            }
            const field = next === "steps" ? numeric[0]?.name : columns[0]?.name;
            if (field)
              classify.mutate({
                field,
                method: next === "steps" ? "natural" : "categories",
                steps,
              });
          }}
        />
        {failedMode && !by && (
          <Select
            label={t.column}
            value=""
            options={{ "": t.choose, ...options }}
            change={(field) => {
              if (field)
                classify.mutate({
                  field,
                  method: failedMode === "steps" ? "natural" : "categories",
                  steps,
                });
            }}
          />
        )}
        {by && (
          <>
            <Select
              label={t.column}
              value={by.field}
              options={options}
              change={(field) => classify.mutate({ field, method: by.method, steps })}
            />
            {by.method !== "categories" && (
              <>
                <Select
                  label={t.method}
                  value={by.method}
                  options={t.methods}
                  change={(method) => classify.mutate({ field: by.field, method, steps })}
                />
                <Amount
                  label={t.count}
                  value={steps}
                  min={2}
                  max={9}
                  step={1}
                  change={(n) => {
                    setSteps(n);
                    classify.mutate({ field: by.field, method: by.method, steps: n });
                  }}
                />
              </>
            )}
            <PalettePicker
              value=""
              categories={mode === "categories"}
              count={by.classes.length}
              choose={(p) =>
                set({
                  by: { ...by, classes: recolour(by.classes, p.colours, mode === "categories") },
                })
              }
            />
            <Classes
              items={classes}
              change={(items) =>
                set({
                  by: {
                    ...by,
                    classes: items.slice(0, by.classes.length),
                    other: items[by.classes.length] ?? null,
                  },
                })
              }
            />
          </>
        )}
      </fieldset>
      {classify.isPending && <small role="status">{t.busy}</small>}
      {(classify.error || rows.error) && (
        <p role="alert">{classify.error?.message ?? rows.error?.message}</p>
      )}
      {(["area", "line", "point"] as const)
        .filter((k) => geometry === "mixed" || geometry === k)
        .map((k) => (
          <details key={k} className="style-section" open={geometry === k && !by}>
            <summary>{t[k]}</summary>
            {k === "line" ? (
              <Stroke line={style.line} change={(line) => set({ line })} colour={!by} />
            ) : (
              <Shape look={style[k]} plain={!by} change={(look) => set({ [k]: look })} />
            )}
          </details>
        ))}
      <details className="style-section">
        <summary>{t.labels}</summary>
        <Select
          label={t.labelField}
          value={labels?.field ?? ""}
          options={{ "": t.off, ...names }}
          change={(field) =>
            set({
              labels: field
                ? { size: 8, colour: "#1b2530", halo: "#ffffff", ...labels, field }
                : null,
            })
          }
        />
        {labels && (
          <>
            <Amount
              label={t.fontSize}
              value={labels.size}
              min={2}
              max={300}
              step={0.5}
              change={(size) => set({ labels: { ...labels, size } })}
            />
            <Colour
              label={en.composer.colour}
              value={labels.colour}
              change={(colour) => set({ labels: { ...labels, colour } })}
            />
            <Choice
              label={t.halo}
              value={!!labels.halo}
              change={(on) => set({ labels: { ...labels, halo: on ? "#ffffff" : null } })}
            />
            <small role="status">{t.omitted(omitted)}</small>
          </>
        )}
      </details>
    </>
  );
}
