import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { type FormEvent, useId, useState } from "react";
import { api, type Selection, unwrap } from "../api/client";
import { en } from "../i18n/en";
import { Dialog } from "../ui/Dialog";
import { KindIcon } from "../ui/KindIcon";

const t = en.composer.add;
const DRAWN = ["raster", "vector"];

/** Datasets from the catalogue, found with the same search as everywhere else. */
export function AddLayerDialog({
  onAdd,
  onClose,
}: {
  onAdd: (what: Selection) => void;
  onClose: () => void;
}) {
  const id = useId();
  const [text, setText] = useState("");
  const [picked, setPicked] = useState<string[]>([]);
  const found = useQuery({
    queryKey: ["search", "composer", text],
    queryFn: () =>
      unwrap(api.POST("/api/search", { body: { query: { text }, limit: 60, sort: "name" } })),
    placeholderData: keepPreviousData,
  });
  const items = (found.data?.items ?? []).filter((item) => item.kind !== "table");
  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (picked.length) onAdd({ uids: picked });
  };
  return (
    <Dialog title={t.title} open onClose={onClose} wide>
      <form onSubmit={submit}>
        <div className="field">
          <label htmlFor={id}>{t.search}</label>
          <input
            id={id}
            type="search"
            value={text}
            autoFocus
            onChange={(event) => setText(event.target.value)}
          />
        </div>
        <ul className="pick-list" aria-label={t.title} aria-busy={found.isPlaceholderData}>
          {items.map((item) => (
            <li key={item.uid}>
              <label className="check">
                <input
                  type="checkbox"
                  checked={picked.includes(item.uid)}
                  onChange={(event) =>
                    setPicked(
                      event.target.checked
                        ? [...picked, item.uid]
                        : picked.filter((uid) => uid !== item.uid),
                    )
                  }
                />
                <KindIcon kind={item.kind} size={14} />
                <span className="name">{item.title ?? item.name}</span>
                {!DRAWN.includes(item.kind) && item.format !== "DXF" && (
                  <span className="quiet">{t.footprints}</span>
                )}
              </label>
            </li>
          ))}
        </ul>
        {found.data && items.length === 0 && <p className="quiet">{t.none}</p>}
        <footer>
          <button type="button" className="plain" onClick={onClose}>
            {en.cancel}
          </button>
          <button type="submit" disabled={picked.length === 0}>
            {t.submit(picked.length)}
          </button>
        </footer>
      </form>
    </Dialog>
  );
}
