import { MapPin, Search, X } from "lucide-react";
import { type KeyboardEvent, useEffect, useId, useRef, useState } from "react";
import type { FoundPlace } from "../api/client";
import { usePlaces } from "../api/queries";
import { en } from "../i18n/en";
import { useAppState } from "../state/state";

const t = en.command;
const PAUSE = 180; // milliseconds without typing before the results follow
const RADIUS = 10_000; // metres around a place that was chosen
const countries = new Intl.DisplayNames(["en"], { type: "region" });

export function SearchBox() {
  const [state, dispatch] = useAppState();
  const [text, setText] = useState(state.text);
  const [open, setOpen] = useState(false);
  const [at, setAt] = useState(-1);
  const input = useRef<HTMLInputElement>(null);
  const id = useId();
  // "roads evora": when the whole text is no place, its last word may be one.
  const [, rest = "", tail = ""] = /^(.*\S)\s+(\S{3,})$/.exec(text.trim()) ?? [];
  const whole = usePlaces(text).data ?? [];
  const ending = usePlaces(tail).data ?? [];
  const isEnding = whole.length === 0 && tail !== "";
  const places = isEnding ? ending : whole;
  const shown = open && text.trim().length >= 2 ? places : [];

  useEffect(() => setText(state.text), [state.text]);
  useEffect(() => {
    if (text === state.text) return;
    const timer = setTimeout(() => dispatch({ do: "text", text }), PAUSE);
    return () => clearTimeout(timer);
  }, [text, state.text, dispatch]);

  useEffect(() => {
    const focus = (event: globalThis.KeyboardEvent) => {
      if (event.key.toLowerCase() !== "k" || !(event.ctrlKey || event.metaKey)) return;
      event.preventDefault();
      input.current?.select();
    };
    window.addEventListener("keydown", focus);
    return () => window.removeEventListener("keydown", focus);
  }, []);

  const go = (place: FoundPlace) => {
    const area = { type: "circle", lon: place.lon, lat: place.lat, radius: RADIUS } as const;
    const left = isEnding ? rest : "";
    dispatch({ do: "text", text: left });
    dispatch({ do: "area", area, name: place.name });
    setText(left);
    setOpen(false);
    setAt(-1);
  };
  const onKeyDown = (event: KeyboardEvent) => {
    if (event.key === "Escape") {
      // The field would empty itself. That is for the second time, when nothing is open.
      if (open) event.preventDefault();
      setOpen(false);
      setAt(-1);
    } else if (event.key === "Enter") {
      const place = shown[at];
      if (place) go(place);
      else dispatch({ do: "text", text });
      setOpen(false);
    } else if ((event.key === "ArrowDown" || event.key === "ArrowUp") && shown.length > 0) {
      event.preventDefault();
      const next = at + (event.key === "ArrowDown" ? 1 : -1);
      setAt(Math.max(-1, Math.min(shown.length - 1, next)));
    }
  };

  return (
    // biome-ignore lint/a11y/noStaticElementInteractions: only notices that the focus has left
    <div
      className="search"
      onBlur={(event) => !event.currentTarget.contains(event.relatedTarget) && setOpen(false)}
    >
      <Search size={15} />
      <input
        ref={input}
        type="search"
        role="combobox"
        aria-expanded={open}
        aria-controls={`${id}-list`}
        aria-activedescendant={at >= 0 ? `${id}-${at}` : undefined}
        aria-label={t.search}
        aria-keyshortcuts="Control+K"
        value={text}
        placeholder={t.search}
        spellCheck={false}
        autoComplete="off"
        onFocus={() => setOpen(true)}
        onChange={(event) => {
          setText(event.target.value);
          setOpen(true);
          setAt(-1);
        }}
        onKeyDown={onKeyDown}
      />
      {text ? (
        <button
          type="button"
          className="icon-button"
          aria-label={t.clear}
          onClick={() => {
            setText("");
            input.current?.focus();
          }}
        >
          <X size={14} />
        </button>
      ) : (
        <kbd>Ctrl K</kbd>
      )}
      {open && (
        <div className="suggestions" id={`${id}-list`}>
          {shown.length > 0 && (
            <>
              <p className="quiet">{t.places}</p>
              <div role="listbox" aria-label={t.places}>
                {shown.map((place, i) => (
                  // biome-ignore lint/a11y/useKeyWithClickEvents: the input handles the keys
                  <div
                    key={`${place.name}-${place.lat}-${place.lon}`}
                    id={`${id}-${i}`}
                    role="option"
                    tabIndex={-1}
                    aria-selected={i === at}
                    // Before the input loses the focus and the list closes.
                    onMouseDown={(event) => event.preventDefault()}
                    onClick={() => go(place)}
                  >
                    <MapPin size={14} />
                    <span className="name">{place.name}</span>
                    <span className="quiet">{place.country && countries.of(place.country)}</span>
                  </div>
                ))}
              </div>
            </>
          )}
          <dl className="tips">
            {t.tip.map(([example, meaning]) => (
              <div key={example}>
                <dt>{example}</dt>
                <dd className="quiet">{meaning}</dd>
              </div>
            ))}
          </dl>
        </div>
      )}
    </div>
  );
}
