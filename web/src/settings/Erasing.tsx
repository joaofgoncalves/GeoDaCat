import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Eraser, TriangleAlert } from "lucide-react";
import { type FormEvent, useId, useState } from "react";
import { api, type CatalogueContents, unwrap } from "../api/client";
import { en, number } from "../i18n/en";
import { chosenBackground, isBasemap } from "../map/basemap";
import { ownBackgrounds, shownLayers } from "../online/shown";
import { useAppState } from "../state/state";
import { Dialog } from "../ui/Dialog";
import { Problem } from "../ui/Problem";

const t = en.erasing;
type Fate = keyof typeof t.fates;
const COUNTED = [
  "sources",
  "datasets",
  "described",
  "tags",
  "projects",
  "searches",
  "maps",
] as const;

/** Says what goes and what stays before anybody can reach the button that does it. */
export function Erasing({ onErased }: { onErased: () => void }) {
  const [asking, setAsking] = useState(false);
  return (
    <>
      <p>{t.text}</p>
      <p className="notice">
        <TriangleAlert size={16} /> {t.warning}
      </p>
      <Listed title={t.goes} lines={t.going} />
      <Listed title={t.stays} lines={t.staying} />
      <Listed title={t.means} lines={t.meaning} />
      <button type="button" className="danger" onClick={() => setAsking(true)}>
        <Eraser size={15} /> {t.open}
      </button>
      {asking && <Confirm onBack={() => setAsking(false)} onDone={onErased} />}
    </>
  );
}

function Listed({ title, lines }: { title: string; lines: readonly string[] }) {
  return (
    <section>
      <h3>{title}</h3>
      <ul className="points">
        {lines.map((line) => (
          <li key={line}>{line}</li>
        ))}
      </ul>
    </section>
  );
}

function Confirm({ onBack, onDone }: { onBack: () => void; onDone: () => void }) {
  const id = useId();
  const client = useQueryClient();
  const [, dispatch] = useAppState();
  const [fate, setFate] = useState<Fate>("make");
  const [word, setWord] = useState("");
  const { data, error } = useQuery({
    queryKey: ["catalogue"],
    queryFn: () => unwrap(api.GET("/api/catalogue")),
    gcTime: 0, // always what is in it now
  });
  const erase = useMutation({
    mutationFn: () =>
      unwrap(api.POST("/api/catalogue/erase", { body: { sure: true, backups: fate } })),
    onSuccess: ({ left }) => {
      for (const what of ["clear", "unmark", "closeTable"] as const) dispatch({ do: what });
      dispatch({ do: "select", uid: null });
      dispatch({ do: "workspace", workspace: "data" });
      // What this browser remembers of layers that are gone.
      shownLayers.set([]);
      ownBackgrounds.set([]);
      if (!isBasemap(chosenBackground.get())) chosenBackground.set("quiet");
      client.removeQueries({ type: "inactive" });
      dispatch({
        do: "notify",
        text: left.length > 0 ? t.left(left) : t.done,
        bad: left.length > 0,
      });
      onDone();
    },
    onSettled: () => client.invalidateQueries(),
  });
  const isSure = word.trim().toLowerCase() === t.word;
  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (isSure && data && !erase.isPending) erase.mutate();
  };
  return (
    <Dialog title={t.title} open onClose={() => !erase.isPending && onBack()}>
      <form onSubmit={submit}>
        <Problem error={error} />
        {data && <Inside data={data} />}
        <fieldset className="choice single" disabled={erase.isPending}>
          <legend>{en.backups.title}</legend>
          {(Object.keys(t.fates) as Fate[])
            .filter((one) => one !== "delete" || (data?.backups ?? 0) > 0)
            .map((one) => (
              <label key={one}>
                <input
                  type="radio"
                  name="fate"
                  checked={fate === one}
                  onChange={() => setFate(one)}
                />
                <span>
                  {t.fates[one]}
                  <small>{t.fateHints[one](data?.backups ?? 0, data?.backup_folders ?? [])}</small>
                </span>
              </label>
            ))}
        </fieldset>
        <div className="field narrow">
          <label htmlFor={`${id}-word`}>{t.confirm}</label>
          <input
            id={`${id}-word`}
            value={word}
            autoComplete="off"
            spellCheck={false}
            disabled={erase.isPending}
            onChange={(event) => setWord(event.target.value)}
          />
        </div>
        {erase.isPending && (
          <p className="quiet" role="status">
            {t.working}
          </p>
        )}
        {erase.error && (
          <p className="bad" role="alert">
            {erase.error.message}
          </p>
        )}
        <footer>
          <button type="button" className="plain" onClick={onBack} disabled={erase.isPending}>
            {en.cancel}
          </button>
          <button type="submit" className="danger" disabled={!isSure || !data || erase.isPending}>
            {erase.isPending ? t.erasing : t.submit}
          </button>
        </footer>
      </form>
    </Dialog>
  );
}

function Inside({ data }: { data: CatalogueContents }) {
  const there = COUNTED.filter((one) => data[one] > 0);
  if (there.length === 0) return <p>{t.empty}</p>;
  return (
    <>
      <p>{t.inside}</p>
      <dl className="counted">
        {there.map((one) => (
          <div key={one}>
            <dt>{t.counted[one]}</dt>
            <dd>{number(data[one])}</dd>
          </div>
        ))}
      </dl>
    </>
  );
}
