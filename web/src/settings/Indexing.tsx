import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useId } from "react";
import { api, type Pace, unwrap } from "../api/client";
import { en } from "../i18n/en";
import { useAppState } from "../state/state";

const t = en.settings.indexing;
const KEY = ["indexing"];
const AUTOMATIC = "automatic";

/** How many files are read at the same time. It works at once, also during a scan. */
export function Indexing() {
  const id = useId();
  const client = useQueryClient();
  const [, dispatch] = useAppState();
  const pace = useQuery({ queryKey: KEY, queryFn: () => unwrap(api.GET("/api/indexing")) }).data;
  const change = useMutation({
    mutationFn: (body: Pace) => unwrap(api.PUT("/api/indexing", { body })),
    onSuccess: (now) => client.setQueryData(KEY, now),
    onError: (error) => dispatch({ do: "notify", text: error.message, bad: true }),
  });
  if (!pace) return null;
  const { parallel, readers } = pace;
  const numbers = Array.from({ length: pace.most - 1 }, (_, i) => i + 2);
  return (
    <section>
      <label className="check">
        <input
          type="checkbox"
          checked={parallel}
          disabled={change.isPending}
          onChange={(event) => change.mutate({ parallel: event.target.checked, readers })}
        />
        {t.parallel}
      </label>
      <p className="quiet check-hint">{t.parallelHint}</p>
      <div className="field">
        <label htmlFor={id}>{t.readers}</label>
        <select
          id={id}
          value={readers ?? AUTOMATIC}
          disabled={!parallel || change.isPending}
          onChange={({ target }) =>
            change.mutate({
              parallel,
              readers: target.value === AUTOMATIC ? null : Number(target.value),
            })
          }
        >
          <option value={AUTOMATIC}>{t.automatic(pace.automatic)}</option>
          {numbers.map((number) => (
            <option key={number}>{number}</option>
          ))}
        </select>
        <small>{t.readersHint}</small>
      </div>
    </section>
  );
}
