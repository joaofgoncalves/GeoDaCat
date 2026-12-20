import { type FormEvent, useState } from "react";
import { explain, type Selection } from "../api/client";
import { en } from "../i18n/en";
import { useAppState } from "../state/state";
import { Dialog } from "../ui/Dialog";
import { save } from "./save";

const t = en.lists;
const FORMATS = ["gpkg", "csv", "geojson", "stac"] as const;
type Format = (typeof FORMATS)[number];
const KEY = "geodacat.list";
const remembered = (): Format => {
  const last = localStorage.getItem(KEY) as Format;
  return FORMATS.includes(last) ? last : "gpkg";
};

/** The datasets themselves as a list: what they are, where they are and their footprints. */
export function ListDialog(props: { what: Selection; count: number; onClose: () => void }) {
  const { what, count, onClose } = props;
  const [format, setFormat] = useState(remembered);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const [, dispatch] = useAppState();

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    localStorage.setItem(KEY, format);
    setBusy(true);
    setProblem(null);
    try {
      const answer = await fetch("/api/lists", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ what, format }),
      });
      if (!answer.ok) throw new Error(explain(await answer.json().catch(() => null)));
      const name = /filename="(.+?)"/.exec(answer.headers.get("content-disposition") ?? "")?.[1];
      save(await answer.blob(), name ?? `datasets.${format}`);
      dispatch({ do: "notify", text: t.saved(count) });
      onClose();
    } catch (error) {
      setProblem((error as Error).message);
      setBusy(false);
    }
  };

  return (
    <Dialog title={t.title(count)} open onClose={onClose}>
      <form onSubmit={submit}>
        <p className="quiet">{t.explain}</p>
        <fieldset className="choice">
          <legend>{en.export.format}</legend>
          {FORMATS.map((one) => (
            <label key={one}>
              <input
                type="radio"
                name="format"
                checked={format === one}
                onChange={() => setFormat(one)}
              />
              <span>
                {t.formats[one].name}
                <small>{t.formats[one].use}</small>
              </span>
            </label>
          ))}
        </fieldset>
        {problem && (
          <p className="bad" role="alert">
            {problem}
          </p>
        )}
        <footer>
          <button type="button" className="plain" onClick={onClose}>
            {en.cancel}
          </button>
          <button type="submit" disabled={busy}>
            {busy ? t.working : t.submit}
          </button>
        </footer>
      </form>
    </Dialog>
  );
}
