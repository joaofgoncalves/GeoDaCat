import { useMutation } from "@tanstack/react-query";
import { api, unwrap } from "../../api/client";
import { en } from "../../i18n/en";
import { rangesOf } from "../../map/image";
import { useView } from "../../map/useImage";
import { type RasterStyle, recolour, setRange } from "../document";
import { Amount, Choice, Classes, PalettePicker, Select } from "./Controls";

const t = en.composer.styles;
type Mode = RasterStyle["mode"];
export function Raster({
  uid,
  style,
  change,
}: {
  uid: string;
  style: RasterStyle | null;
  change: (style: RasterStyle | null) => void;
}) {
  const view = useView(uid);
  const available = view.data?.bands ?? [];
  const combinations = (view.data?.looks ?? []).filter((l) => l.bands.length > 1);
  const bands = Object.fromEntries(
    available.map((b) => [
      String(b.number),
      [b.number, b.name || b.meaning].filter(Boolean).join(" · "),
    ]),
  );
  const modes: Record<string, string> = { "": t.usual, ...t.modes };
  if (available.length < 3) delete modes.rgb;
  if (available.length < 2) delete modes.index;
  const load = useMutation({
    mutationFn: async ({
      mode,
      bands,
      full = false,
      preset = "",
    }: {
      mode: Mode;
      bands: number[];
      full?: boolean;
      preset?: string;
    }): Promise<RasterStyle> => {
      const look = combinations.find((l) => l.id === preset);
      if (mode === "classes") {
        return (await unwrap(
          api.GET("/api/maps/classes/{uid}", {
            params: { path: { uid }, query: { band: bands[0] ?? 1 } },
          }),
        )) as RasterStyle;
      }
      const stats = await unwrap(
        api.GET("/api/datasets/{uid}/statistics", {
          params: {
            path: { uid },
            query: {
              bands: bands.join(","),
              mode: "plain",
              index: mode === "index",
            },
          },
        }),
      );
      const ranges = rangesOf(stats, full ? "full" : "each", look?.range);
      for (const r of ranges) if (r[1] <= r[0]) r[1] = r[0] + Math.max(Math.abs(r[0]), 1) * 1e-6;
      const ramp = look?.index
        ? look.ramp
        : mode === style?.mode
          ? style.ramp
          : mode === "relief"
            ? "land"
            : mode === "index"
              ? "health"
              : style && style.mode !== "classes"
                ? style.ramp
                : "viridis";
      return {
        mode,
        bands,
        ranges,
        ramp,
        reverse: style?.reverse ?? false,
        steps: style?.steps ?? 5,
        middle:
          style?.middle != null &&
          ranges[0] &&
          style.middle > ranges[0][0] &&
          style.middle < ranges[0][1]
            ? style.middle
            : null,
        sun: mode === "relief" ? (style?.sun ?? null) : null,
        classes: [],
      };
    },
    onSuccess: change,
  });
  const set = (patch: Partial<RasterStyle>) => {
    if (style) change({ ...style, ...patch });
  };
  const current = style?.mode ?? "";
  const range = style?.ranges[0];
  return (
    <>
      <fieldset className="style-group" disabled={load.isPending}>
        <Select
          label={t.look}
          value={current}
          options={modes}
          change={(value) => {
            const mode = value as Mode | "";
            if (!mode) {
              load.reset();
              change(null);
              return;
            }
            if (
              style &&
              ["stretched", "relief", "steps"].includes(style.mode) &&
              ["stretched", "relief", "steps"].includes(mode)
            ) {
              if (!style.sun) {
                set({ mode });
                return;
              }
              load.mutate({ mode, bands: style.bands });
              return;
            }
            const look = combinations.find((l) =>
              mode === "index" ? l.index : mode === "rgb" && l.bands.length === 3,
            );
            load.mutate({
              mode,
              bands:
                look?.bands ??
                (mode === "rgb" ? [1, 2, 3] : mode === "index" ? [1, 2] : [style?.bands[0] ?? 1]),
              preset: look?.id,
            });
          }}
        />
        {style && (
          <>
            {combinations.length > 0 && (
              <Select
                label={t.preset}
                value=""
                options={{
                  "": t.choose,
                  ...Object.fromEntries(
                    combinations.map((l) => [l.id, en.image.looks[l.id] ?? l.id]),
                  ),
                }}
                change={(id) => {
                  const look = combinations.find((l) => l.id === id);
                  if (look)
                    load.mutate({
                      mode: look.index ? "index" : "rgb",
                      bands: look.bands,
                      preset: id,
                    });
                }}
              />
            )}
            {available.length > 1 &&
              style.bands.map((b, i) => {
                const label =
                  (current === "rgb" ? t.channels[i] : current === "index" ? t.pair[i] : t.band) ??
                  t.band;
                return (
                  <Select
                    key={label}
                    label={label}
                    value={String(b)}
                    options={bands}
                    change={(v) =>
                      load.mutate({
                        mode: style.mode,
                        bands: style.bands.map((x, j) => (i === j ? Number(v) : x)),
                      })
                    }
                  />
                );
              })}
            {current === "index" && <small>{t.indexHint}</small>}
            {style.sun && (
              <button type="button" onClick={() => change({ ...style, sun: null })}>
                {en.composer.tint}
              </button>
            )}
            {!style.sun &&
              current !== "rgb" &&
              (current === "classes" ? (
                <>
                  {style.classes.length <= 12 && (
                    <PalettePicker
                      value=""
                      categories
                      count={style.classes.length}
                      choose={(p) =>
                        set({ ramp: p.name, classes: recolour(style.classes, p.colours, true) })
                      }
                    />
                  )}
                  <Classes items={style.classes} change={(classes) => set({ classes })} />
                </>
              ) : (
                <>
                  <PalettePicker
                    value={style.ramp}
                    choose={(p) => {
                      const patch: Partial<RasterStyle> = { ramp: p.name, classes: [] };
                      if (p.family === "diverging" && range && style.middle === null) {
                        const extent = Math.max(...range.map(Math.abs));
                        patch.ranges = [[-extent, extent]];
                        patch.middle = 0;
                      } else if (p.family !== "diverging") patch.middle = null;
                      set(patch);
                    }}
                  />
                  <Choice
                    label={t.reverse}
                    value={style.reverse}
                    change={(reverse) => set({ reverse })}
                  />
                  {current === "steps" && (
                    <Amount
                      label={t.count}
                      value={style.steps}
                      min={2}
                      max={9}
                      step={1}
                      change={(steps) => set({ steps })}
                    />
                  )}
                </>
              ))}
            {!style.sun && current !== "classes" && (
              <details className="style-section">
                <summary>{t.range}</summary>
                <div className="style-actions">
                  {[false, true].map((full) => (
                    <button
                      type="button"
                      key={String(full)}
                      onClick={() => load.mutate({ mode: style.mode, bands: style.bands, full })}
                    >
                      {full ? t.full : t.percent}
                    </button>
                  ))}
                </div>
                {style.ranges.map(([lo, hi], i) => {
                  const prefix = current === "rgb" ? `${t.channels[i]} ` : "";
                  return (
                    <div key={prefix} className="style-group">
                      <Amount
                        label={prefix + t.low}
                        value={lo}
                        min={-Number.MAX_VALUE}
                        max={hi}
                        change={(v) => change(setRange(style, i, [v, hi]))}
                      />
                      <Amount
                        label={prefix + t.high}
                        value={hi}
                        min={lo}
                        max={Number.MAX_VALUE}
                        change={(v) => change(setRange(style, i, [lo, v]))}
                      />
                    </div>
                  );
                })}
                {range && current !== "rgb" && (
                  <>
                    <Choice
                      label={t.centre}
                      value={style.middle !== null}
                      change={(v) => set({ middle: v ? (range[0] + range[1]) / 2 : null })}
                    />
                    {style.middle !== null && (
                      <Amount
                        label={t.middle}
                        value={style.middle}
                        min={range[0]}
                        max={range[1]}
                        change={(middle) => {
                          if (middle > range[0] && middle < range[1]) set({ middle });
                        }}
                      />
                    )}
                  </>
                )}
              </details>
            )}
          </>
        )}
      </fieldset>
      {load.isPending && <small role="status">{t.busy}</small>}
      {(load.error || view.error) && (
        <p role="alert">{load.error?.message ?? view.error?.message}</p>
      )}
    </>
  );
}
