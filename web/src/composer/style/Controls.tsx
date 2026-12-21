import { useQuery } from "@tanstack/react-query";
import { Check, Eye } from "lucide-react";
import { useRef, useState } from "react";
import { api, unwrap } from "../../api/client";
import type { components } from "../../api/schema";
import { en } from "../../i18n/en";

const t = en.composer.styles;
export type Palette = components["schemas"]["Palette"];

export function Select<T extends string>({
  label,
  value,
  options,
  change,
}: {
  label: string;
  value: T;
  options: Record<T, string>;
  change: (value: T) => void;
}) {
  return (
    <label className="field">
      {label}
      <select value={value} onChange={(event) => change(event.currentTarget.value as T)}>
        {Object.entries<string>(options).map(([v, name]) => (
          <option key={v} value={v}>
            {name}
          </option>
        ))}
      </select>
    </label>
  );
}

export function Choice({
  label,
  value,
  change,
}: {
  label: string;
  value: boolean;
  change: (v: boolean) => void;
}) {
  return (
    <label className="check">
      <input
        type="checkbox"
        checked={value}
        onChange={(event) => change(event.currentTarget.checked)}
      />
      {label}
    </label>
  );
}

export function Colour({
  label,
  value,
  change,
}: {
  label: string;
  value: string;
  change: (v: string) => void;
}) {
  return (
    <label className="style-colour">
      {label}
      <input type="color" value={value} onChange={(event) => change(event.currentTarget.value)} />
    </label>
  );
}

export function Amount({
  label,
  value,
  change,
  min = 0.05,
  max = 20,
  step = 0.05,
}: {
  label: string;
  value: number;
  change: (v: number) => void;
  min?: number;
  max?: number;
  step?: number;
}) {
  return (
    <label className="style-colour">
      {label}
      <input
        key={value}
        type="number"
        defaultValue={value}
        min={min}
        max={max}
        step={step}
        onKeyDown={(e) => {
          if (e.key === "Enter") e.currentTarget.blur();
        }}
        onBlur={(e) => {
          const v = e.currentTarget.valueAsNumber;
          if (v >= min && v <= max && v !== value && (step !== 1 || Number.isInteger(v))) change(v);
          else e.currentTarget.value = String(value);
        }}
      />
    </label>
  );
}

export function PalettePicker({
  value,
  choose,
  categories = false,
  count = 0,
}: {
  value: string;
  choose: (row: Palette) => void;
  categories?: boolean;
  count?: number;
}) {
  const rows = useQuery({
    queryKey: ["palettes"],
    queryFn: () => unwrap(api.GET("/api/maps/colours")),
    staleTime: Infinity,
  });
  const button = useRef<HTMLButtonElement>(null);
  const [open, setOpen] = useState(false);
  const image = (name: string) => (
    <img src={`/api/maps/colours/${encodeURIComponent(name)}`} alt="" width="90" height="12" />
  );
  const badge = (
    <span title={t.safe}>
      <Eye size={14} aria-hidden="true" />
      <span className="hidden">{t.safe}</span>
    </span>
  );
  return (
    <div className="ramp-picker">
      <button
        className="ramp-sample"
        type="button"
        ref={button}
        aria-expanded={open}
        onClick={() => setOpen(!open)}
      >
        {t.ramp} {value && image(value)} {value || t.custom}{" "}
        {rows.data?.find((r) => r.name === value)?.safe && badge}
      </button>
      {open && (
        <div className="ramp-options">
          {rows.data
            ?.filter((p) =>
              categories
                ? p.family === "categorical" && p.colours.length >= count
                : p.family !== "categorical",
            )
            .map((p) => (
              <button
                className="ramp-sample"
                key={p.name}
                type="button"
                aria-pressed={p.name === value}
                title={p.source}
                onClick={() => {
                  choose(p);
                  setOpen(false);
                  button.current?.focus();
                }}
              >
                {image(p.name)} {p.name} {p.safe && badge}
                {p.name === value && <Check size={12} />}
              </button>
            ))}
          <small className="quiet">{t.safe}</small>
        </div>
      )}
      {rows.error && <p role="alert">{rows.error.message}</p>}
    </div>
  );
}

type Item = { value: string | number; visible: boolean; colour: string; name: string };
export function Classes<T extends Item>({
  items,
  change,
}: {
  items: T[];
  change: (next: T[]) => void;
}) {
  return (
    <details className="style-section">
      <summary>
        {t.classes} ({items.length})
      </summary>
      {items.map((item, i) => {
        const set = (patch: Partial<Item>) =>
          change(items.map((one, n) => (n === i ? { ...one, ...patch } : one)));
        const name = String(item.value) || item.name;
        return (
          <div key={item.value} className="style-row">
            <input
              type="checkbox"
              aria-label={t.show(name)}
              checked={item.visible}
              onChange={(e) => set({ visible: e.currentTarget.checked })}
            />
            <input
              type="color"
              aria-label={t.colour(name)}
              value={item.colour}
              onChange={(e) => set({ colour: e.currentTarget.value })}
            />
            <input
              aria-label={t.rename(name)}
              title={name}
              maxLength={200}
              value={item.name}
              onChange={(e) => set({ name: e.currentTarget.value })}
            />
          </div>
        );
      })}
    </details>
  );
}
