import { Plus } from "lucide-react";
import { type KeyboardEvent, useId, useState } from "react";
import { en, number } from "../i18n/en";
import { useTags } from "./queries";
import { splitTags } from "./words";

const t = en.tags;
const SHOWN = 8;

interface Props {
  /** Tags that need not be offered, because they are there already. */
  has: string[];
  onAdd: (names: string[]) => void;
  autoFocus?: boolean;
  /** Tells a form what stands in the field, so that it is not lost when somebody saves. */
  onText?: (text: string) => void;
}

/** A field for tags, which offers those that exist while somebody types. */
export function TagInput({ has, onAdd, autoFocus, onText }: Props) {
  const id = useId();
  const [text, write] = useState("");
  const setText = (next: string) => {
    write(next);
    onText?.(next);
  };
  const [focused, setFocused] = useState(false);
  const [at, setAt] = useState(-1);
  const known = useTags().data ?? [];
  const wanted = text.trim().toLocaleLowerCase();
  const taken = new Set(has.map((name) => name.toLocaleLowerCase()));
  const offers = known
    .filter(({ name }) => !taken.has(name.toLocaleLowerCase()))
    .filter(({ name }) => name.toLocaleLowerCase().includes(wanted))
    .sort((a, b) => b.datasets - a.datasets)
    .slice(0, SHOWN);
  const isNew = wanted !== "" && !known.some(({ name }) => name.toLocaleLowerCase() === wanted);
  const open = focused && (offers.length > 0 || isNew);

  const add = (names: string[]) => {
    if (names.length > 0) onAdd(names);
    setText("");
    setAt(-1);
  };
  const onKeyDown = (event: KeyboardEvent) => {
    if (event.key === "ArrowDown" || event.key === "ArrowUp") {
      event.preventDefault();
      const step = event.key === "ArrowDown" ? 1 : -1;
      setAt((old) => Math.max(-1, Math.min(offers.length - 1, old + step)));
    } else if (event.key === "Enter") {
      event.preventDefault();
      const offer = offers[at];
      add(offer ? [offer.name] : splitTags(text));
    } else if (event.key === "Escape" && text) {
      event.stopPropagation();
      setText("");
    }
  };
  return (
    <div className="tag-input">
      <input
        role="combobox"
        aria-label={t.add}
        aria-expanded={open}
        aria-controls={`${id}-list`}
        aria-activedescendant={at >= 0 ? `${id}-${at}` : undefined}
        value={text}
        placeholder={t.add}
        autoComplete="off"
        // biome-ignore lint/a11y/noAutofocus: opened to fill in this field
        autoFocus={autoFocus}
        onChange={(event) => {
          setText(event.target.value);
          setAt(-1);
        }}
        onFocus={() => setFocused(true)}
        onBlur={() => setFocused(false)}
        onKeyDown={onKeyDown}
      />
      {open && (
        // biome-ignore lint/a11y/noStaticElementInteractions: keeps the focus in the field
        <div className="offers" onMouseDown={(event) => event.preventDefault()}>
          <div id={`${id}-list`} role="listbox" aria-label={t.known}>
            {offers.map((tag, i) => (
              // biome-ignore lint/a11y/useKeyWithClickEvents: the field handles the keys
              <div
                key={tag.id}
                id={`${id}-${i}`}
                role="option"
                tabIndex={-1}
                aria-selected={i === at}
                onClick={() => add([tag.name])}
              >
                <span className="name">{tag.name}</span>
                <span className="count">{number(tag.datasets)}</span>
              </div>
            ))}
          </div>
          {isNew && (
            <button type="button" tabIndex={-1} onClick={() => add(splitTags(text))}>
              <Plus size={13} /> {t.create(splitTags(text))}
            </button>
          )}
        </div>
      )}
    </div>
  );
}
