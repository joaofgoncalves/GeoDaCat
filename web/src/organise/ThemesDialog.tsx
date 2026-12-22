import { Trash2 } from "lucide-react";
import { type FormEvent, useId, useState } from "react";
import { en } from "../i18n/en";
import { useAccess } from "../network/access";
import { Dialog } from "../ui/Dialog";
import { Problem } from "../ui/Problem";
import { useForgetWord, useTeach, useThemes } from "./queries";

const t = en.themes;

/** What themes are recognised by. Words of the users come first, here and in the program. */
export function ThemesDialog({ onClose }: { onClose: () => void }) {
  const id = useId();
  const { may_change } = useAccess();
  const { data: found, error } = useThemes();
  const teach = useTeach();
  const forget = useForgetWord();
  const [word, setWord] = useState("");
  const [theme, setTheme] = useState("");
  const submit = (event: FormEvent) => {
    event.preventDefault();
    teach.mutate({ words: [word], theme: theme.trim() }, { onSuccess: () => setWord("") });
  };
  return (
    <Dialog title={t.manage} open onClose={onClose}>
      <p className="quiet">{t.manageHint}</p>
      {may_change && (
        <form className="new-word" onSubmit={submit}>
          <div className="field">
            <label htmlFor={`${id}-word`}>{t.word}</label>
            <input
              id={`${id}-word`}
              value={word}
              placeholder={t.wordExample}
              onChange={(event) => setWord(event.target.value)}
            />
          </div>
          <div className="field">
            <label htmlFor={`${id}-theme`}>{t.standsFor}</label>
            <input
              id={`${id}-theme`}
              list={`${id}-themes`}
              value={theme}
              placeholder={t.leaveEmpty}
              onChange={(event) => setTheme(event.target.value)}
            />
            <datalist id={`${id}-themes`}>
              {found?.themes.map(({ name }) => (
                <option key={name} value={name} />
              ))}
            </datalist>
          </div>
          <button type="submit" disabled={word.trim().length < 2 || teach.isPending}>
            {t.add}
          </button>
        </form>
      )}
      <Problem error={error} />
      <h3>{t.own}</h3>
      {found?.own.length === 0 && <p className="quiet">{t.noOwn}</p>}
      <ul className="lines">
        {found?.own.map((one) => (
          <li key={one.word}>
            <span className="name">
              {one.shown} <span className="quiet">→ {one.theme || t.nothing}</span>
            </span>
            {may_change && (
              <button
                type="button"
                className="icon-button"
                aria-label={t.forget(one.shown)}
                title={t.forget(one.shown)}
                onClick={() => forget.mutate(one)}
              >
                <Trash2 size={14} />
              </button>
            )}
          </li>
        ))}
      </ul>
      <h3>{t.known}</h3>
      <p className="quiet">{t.knownHint}</p>
      {found?.themes.map(({ name, known }) => (
        <details key={name} className="known-words">
          <summary>{name}</summary>
          <p>{known.map((one) => one.replace("*", "…")).join(", ")}</p>
        </details>
      ))}
    </Dialog>
  );
}
