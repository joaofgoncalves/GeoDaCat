import { useId } from "react";
import { useSources } from "../api/queries";
import { en } from "../i18n/en";
import { shelvesOf } from "./choosing";

const t = en.services.dialog;

export function ShelfField({ value, onChange }: { value: string; onChange: (v: string) => void }) {
  const id = useId();
  const shelves = shelvesOf(useSources().data);
  return (
    <div className="field">
      <label htmlFor={id}>{en.services.shelf.field}</label>
      <input
        id={id}
        value={value}
        list={`${id}-list`}
        maxLength={100}
        placeholder={en.services.shelf.none}
        onChange={(event) => onChange(event.target.value)}
      />
      <datalist id={`${id}-list`}>
        {shelves.map((one) => (
          <option key={one} value={one} />
        ))}
      </datalist>
    </div>
  );
}

/** Map tiles cannot say by themselves who made them and how far they go. */
export function TileFields({
  credit,
  onCredit,
  zooms,
  onZooms,
}: {
  credit: string;
  onCredit: (credit: string) => void;
  zooms: number[];
  onZooms: (zooms: number[]) => void;
}) {
  const id = useId();
  const [from = 0, to = 19] = zooms;
  const zoom = (which: "from" | "to", value: number, set: (value: number) => void) => (
    <div className="field">
      <label htmlFor={`${id}-${which}`}>{t.zoom[which]}</label>
      <input
        id={`${id}-${which}`}
        type="number"
        min={0}
        max={24}
        required
        value={Number.isNaN(value) ? "" : value}
        onChange={(event) => set(event.target.valueAsNumber)}
      />
    </div>
  );
  return (
    <>
      <CreditField value={credit} onChange={onCredit} hint={t.creditOfTiles} />
      <div className="two-columns">
        {zoom("from", from, (value) => onZooms([value, to]))}
        {zoom("to", to, (value) => onZooms([from, value]))}
      </div>
    </>
  );
}

export function CreditField({
  value,
  onChange,
  hint,
}: {
  value: string;
  onChange: (credit: string) => void;
  hint: string;
}) {
  const id = useId();
  return (
    <div className="field">
      <label htmlFor={id}>{t.credit}</label>
      <input
        id={id}
        value={value}
        maxLength={500}
        onChange={(event) => onChange(event.target.value)}
      />
      <small>{hint}</small>
    </div>
  );
}
