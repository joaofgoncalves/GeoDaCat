import { useVirtualizer } from "@tanstack/react-virtual";
import { Search } from "lucide-react";
import { useId, useMemo, useRef, useState } from "react";
import type { ServiceLayer } from "../api/client";
import { en } from "../i18n/en";
import { type Line, linesOf, matching } from "./choosing";

const t = en.services.chooser;
const HEIGHT = { folder: 28, layer: 40 };

interface Props {
  layers: ServiceLayer[];
  chosen: ReadonlySet<string>;
  onChange: (chosen: ReadonlySet<string>) => void;
}

/** The layers of a service with boxes to tick. Large services have thousands of them. */
export function LayerChooser({ layers, chosen, onChange }: Props) {
  const id = useId();
  const [text, setText] = useState("");
  const found = useMemo(() => matching(layers, text), [layers, text]);
  const lines = useMemo(() => linesOf(found), [found]);
  const box = useRef<HTMLDivElement>(null);
  const rows = useVirtualizer({
    count: lines.length,
    getScrollElement: () => box.current,
    estimateSize: (i) => (lines[i]?.folder === undefined ? HEIGHT.layer : HEIGHT.folder),
    overscan: 12,
  });
  const allFound = found.length > 0 && found.every((one) => chosen.has(one.name));
  const tick = (names: string[], on: boolean) => {
    const next = new Set(chosen);
    for (const name of names) on ? next.add(name) : next.delete(name);
    onChange(next);
  };
  return (
    <fieldset className="layer-chooser">
      <legend>{t.title}</legend>
      <div className="chooser-tools">
        <label className="search-field">
          <Search size={13} />
          <input
            type="search"
            value={text}
            placeholder={t.search}
            aria-label={t.search}
            onChange={(event) => setText(event.target.value)}
          />
        </label>
        <label className="check">
          <input
            type="checkbox"
            checked={allFound}
            disabled={found.length === 0}
            onChange={() =>
              tick(
                found.map((one) => one.name),
                !allFound,
              )
            }
          />
          {text ? t.allFound(found.length) : t.all}
        </label>
        <span className="quiet" role="status">
          {t.count(chosen.size, layers.length)}
        </span>
      </div>
      <section
        className="chooser-list"
        ref={box}
        // biome-ignore lint/a11y/noNoninteractiveTabindex: a list that scrolls must be reachable
        tabIndex={0}
        aria-label={t.title}
        style={{ height: `min(${rows.getTotalSize() + 2}px, 34vh, 300px)` }}
      >
        <div style={{ height: rows.getTotalSize(), position: "relative" }}>
          {rows.getVirtualItems().map((row) => {
            const line = lines[row.index] as Line;
            const place = { height: row.size, transform: `translateY(${row.start}px)` };
            if (line.folder !== undefined) {
              return (
                <p key={row.key} className="chooser-folder" style={place}>
                  {line.folder}
                </p>
              );
            }
            const { layer } = line;
            return (
              <label key={row.key} className="chooser-layer" style={place} title={layer.abstract}>
                <input
                  type="checkbox"
                  checked={chosen.has(layer.name)}
                  aria-describedby={
                    layer.abstract || layer.is_group ? `${id}-${row.index}` : undefined
                  }
                  onChange={(event) => tick([layer.name], event.target.checked)}
                />
                <span className="name">{layer.title}</span>
                <small id={`${id}-${row.index}`}>
                  {layer.is_group ? t.group : layer.abstract || layer.name}
                </small>
              </label>
            );
          })}
        </div>
        {found.length === 0 && <p className="quiet pad">{t.none}</p>}
      </section>
      <p className="quiet">{chosen.size === layers.length ? t.everything : t.some}</p>
    </fieldset>
  );
}

export const allOf = (layers: ServiceLayer[]) => new Set(layers.map((one) => one.name));

/** All of a small service. Of a large one, the user picks what is wanted. */
export const FEW = 30;
export function firstChoice(layers: ServiceLayer[]): ReadonlySet<string> {
  if (layers.length > FEW) return new Set();
  // A group shows again what its layers show, and not every service can draw it.
  const single = layers.filter((one) => !one.is_group);
  return allOf(single.length ? single : layers);
}
