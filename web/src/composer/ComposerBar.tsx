import { CircleHelp, X } from "lucide-react";
import { type ReactNode, useId, useRef, useState } from "react";
import { en } from "../i18n/en";
import { stored } from "../ui/stored";

const t = en.composer.help;
const recipes = t.recipes.flatMap((group) => group.items);
const last = stored("geodacat.mapRecipe", "");

export function ComposerBar({ children }: { children: ReactNode }) {
  const [open, setOpen] = useState(false);
  const source = useRef<HTMLButtonElement>(null);
  const id = useId();
  const title = last.use();
  const recipe = recipes.find((item) => item.title === title) ?? recipes[0];
  function close() {
    setOpen(false);
    source.current?.focus();
  }
  return (
    <>
      <header className="composer-bar">
        {children}
        <button
          className="toggle"
          type="button"
          ref={source}
          aria-expanded={open}
          aria-controls={open ? id : undefined}
          onClick={() => setOpen(!open)}
        >
          <CircleHelp size={16} aria-hidden="true" />
          {t.button}
        </button>
      </header>
      {open && recipe && (
        <section
          className="map-recipes"
          id={id}
          aria-label={t.button}
          onKeyDown={(e) => {
            if (e.key === "Escape") close();
          }}
        >
          <label>
            {t.topic}
            <select value={recipe.title} onChange={(event) => last.set(event.target.value)}>
              {t.recipes.map((group) => (
                <optgroup key={group.group} label={group.group}>
                  {group.items.map((item) => (
                    <option key={item.title}>{item.title}</option>
                  ))}
                </optgroup>
              ))}
            </select>
          </label>
          <ol aria-live="polite" aria-atomic="true">
            {recipe.steps.map((step) => (
              <li key={step}>{step}</li>
            ))}
          </ol>
          <button
            type="button"
            className="icon-button"
            aria-label={t.close}
            title={t.close}
            onClick={close}
          >
            <X size={16} />
          </button>
        </section>
      )}
    </>
  );
}
