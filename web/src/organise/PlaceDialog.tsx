import { useQuery } from "@tanstack/react-query";
import { SquareDashed } from "lucide-react";
import { useState } from "react";
import { api, type Details, type Selection, unwrap } from "../api/client";
import { en } from "../i18n/en";
import { useLayout } from "../shell/layout";
import { useAppState } from "../state/state";
import { Dialog } from "../ui/Dialog";
import { usePlace } from "./queries";

const t = en.place;

interface Props {
  what: Selection;
  count: number;
  /** With a single dataset there are suggestions, and its area can be drawn. */
  dataset?: Details;
  onClose: () => void;
}

/** Whether the file has coordinates that a coordinate system could make sense of. */
export const hasCoordinates = ({ facts }: Details) => Boolean(facts.extent ?? facts.transform);

/** Says where data lies that does not say so itself. Only the catalogue learns about it. */
export function PlaceDialog({ what, count, dataset, onClose }: Props) {
  const [text, setText] = useState("");
  const [chosen, setChosen] = useState<string | null>(null);
  const [, dispatch] = useAppState();
  const layout = useLayout();
  const place = usePlace();
  const uid = dataset?.uid ?? "";
  const canUseCrs = !dataset || hasCoordinates(dataset);
  const suggested = useQuery({
    queryKey: ["crs", uid],
    queryFn: () => unwrap(api.GET("/api/datasets/{uid}/crs", { params: { path: { uid } } })),
    enabled: dataset !== undefined && canUseCrs,
  }).data;
  const found = useQuery({
    queryKey: ["crs", "search", text],
    queryFn: () => unwrap(api.GET("/api/crs", { params: { query: { text } } })),
    enabled: text.trim().length >= 2,
    staleTime: Number.POSITIVE_INFINITY,
  }).data;
  const shown = text.trim().length >= 2 ? found : suggested;
  const submit = (crs: string | null) =>
    place.mutate({ what, crs, ring: null }, { onSuccess: onClose });
  const drawIt = () => {
    if (!dataset) return;
    layout?.open("map");
    dispatch({ do: "placing", target: { uid, name: dataset.title ?? dataset.name } });
    onClose();
  };
  return (
    <Dialog title={dataset ? t.titleOne(dataset.name) : t.titleMany(count)} open onClose={onClose}>
      <p>{canUseCrs ? t.text : t.noCoordinates}</p>
      {canUseCrs && (
        <>
          <div className="field">
            <label htmlFor="place-crs">{t.crs}</label>
            <input
              id="place-crs"
              type="search"
              value={text}
              placeholder={t.example}
              autoComplete="off"
              onChange={(event) => {
                setText(event.target.value);
                setChosen(null);
              }}
            />
          </div>
          {shown && shown.length > 0 && (
            <fieldset className="systems">
              <legend className="quiet">{text.trim().length >= 2 ? t.found : t.suggested}</legend>
              {shown.map((crs) => (
                <label key={crs.code}>
                  <input
                    type="radio"
                    name="crs"
                    checked={chosen === crs.code}
                    onChange={() => setChosen(crs.code)}
                  />
                  <span>
                    {crs.name}
                    <small>
                      {crs.code}
                      {crs.near && `, ${t.near}`}
                    </small>
                  </span>
                </label>
              ))}
            </fieldset>
          )}
          {shown?.length === 0 && <p className="quiet">{t.none}</p>}
        </>
      )}
      <p className="quiet">{t.promise}</p>
      <footer>
        {dataset?.own_place && (
          <button type="button" className="plain start" onClick={() => submit(null)}>
            {t.remove}
          </button>
        )}
        {dataset && layout && (
          <button type="button" className="plain" onClick={drawIt}>
            <SquareDashed size={15} /> {t.draw}
          </button>
        )}
        {canUseCrs && (
          <button
            type="button"
            disabled={!chosen || place.isPending}
            onClick={() => submit(chosen)}
          >
            {t.submit}
          </button>
        )}
      </footer>
    </Dialog>
  );
}
