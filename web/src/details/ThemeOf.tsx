import { useState } from "react";
import type { Details } from "../api/client";
import { en } from "../i18n/en";
import { ThemesDialog } from "../organise/ThemesDialog";
import { reasons } from "../organise/words";
import { Hint } from "../ui/Hint";

const t = en.themes;

/** The theme with how sure it is and why. A guess has to look like one. */
export function ThemeOf({
  dataset,
  onEdit,
}: {
  dataset: Details;
  onEdit?: (() => void) | undefined;
}) {
  const [words, setWords] = useState(false);
  const { theme, theme_certainty: certainty, theme_why: why } = dataset;
  if (certainty === "yours") return theme ? `${theme}, ${en.details.yours}` : null;
  const isGuess = certainty !== "taught" && certainty !== "stated";
  return (
    <span className="with-hint">
      <span className={theme ? undefined : "quiet"}>{theme ?? t.none}</span>
      <Hint label={t.about} tone={certainty === "unsure" ? "doubt" : isGuess ? "guess" : "fact"}>
        <p>
          <strong>{t.certainty[certainty ?? "none"]}</strong>
        </p>
        {why && <p>{t.because(reasons(why.because))}</p>}
        {why?.other && <p>{t.other(why.other)}</p>}
        {isGuess && <p>{t.check}</p>}
        {onEdit && (
          <span className="actions">
            <button type="button" className="plain" onClick={onEdit}>
              {t.choose}
            </button>
            <button type="button" className="plain" onClick={() => setWords(true)}>
              {t.manage}…
            </button>
          </span>
        )}
      </Hint>
      {words && <ThemesDialog onClose={() => setWords(false)} />}
    </span>
  );
}
