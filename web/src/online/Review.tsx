import { ArrowLeft, Check, LoaderCircle, X } from "lucide-react";
import { useEffect, useId, useRef, useState } from "react";
import type { FoundService, Source } from "../api/client";
import { en } from "../i18n/en";
import { useAppState } from "../state/state";
import { setFolds } from "../ui/Fold";
import { grouped } from "./choosing";
import { ShelfField } from "./fields";
import { FEW, firstChoice, LayerChooser } from "./LayerChooser";
import type { Offer, Way } from "./offers";
import { useAddService, useAsked } from "./queries";

const t = en.services.review;
const kinds = en.services.kinds;

interface Choice {
  way?: number;
  layers?: ReadonlySet<string>;
}

/** The chosen services say what they have. Those that answer can be added at once. */
export function Review({
  offers,
  onLeaveOut,
  onBack,
  onClose,
}: {
  offers: Offer[];
  onLeaveOut: (offer: Offer) => void;
  onBack: () => void;
  onClose: () => void;
}) {
  const [, dispatch] = useAppState();
  const [choices, setChoices] = useState<Record<string, Choice>>({});
  const [shelves, setShelves] = useState<Record<string, string>>({});
  const [added, setAdded] = useState<Record<string, Source>>({});
  const [refused, setRefused] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);
  const top = useRef<HTMLDivElement>(null);
  useEffect(() => top.current?.focus({ preventScroll: true }), []); // the button that led here is gone
  const add = useAddService();
  const wayOf = ({ key, service }: Offer) => service.ways[choices[key]?.way ?? 0] as Way;
  const answers = useAsked(offers.map(wayOf));
  const shelfOf = (institution: string) => shelves[institution] ?? institution;
  const rows = offers.map((offer, i) => {
    const answer = answers[i];
    const found = answer?.data;
    const layers = found ? (choices[offer.key]?.layers ?? firstChoice(found.layers)) : new Set("");
    const isDone = offer.key in added || (found?.known ?? null) !== null;
    return { offer, answer, found, layers, isDone };
  });
  const ready = rows.filter((one) => one.found && !one.isDone && one.layers.size > 0);
  const waiting = rows.filter((one) => one.answer?.isPending).length;
  const change = (key: string, next: Choice) =>
    setChoices({ ...choices, [key]: { ...choices[key], ...next } });

  const addAll = async () => {
    setBusy(true);
    const done: Source[] = [];
    let failed = 0;
    for (const { offer, found, layers } of ready) {
      const { service, institution, key } = offer;
      const { layers: all, kind, address } = found as FoundService;
      const isTiles = kind === "tiles";
      try {
        const source = await add.mutateAsync({
          address,
          pasted: wayOf(offer).address,
          user: "",
          password: "",
          kind,
          name: service.name,
          shelf: shelfOf(institution).trim(),
          options: {
            layers: layers.size === all.length ? null : [...layers],
            credit: isTiles ? service.credit : "",
            title: isTiles ? service.name : "",
            provider: "",
            terms: "",
            abstract: "",
            from_zoom: service.from_zoom,
            to_zoom: service.to_zoom,
          },
        });
        done.push(source);
        setAdded((before) => ({ ...before, [key]: source }));
      } catch (error) {
        failed += 1;
        setRefused((before) => ({ ...before, [key]: (error as Error).message }));
      }
    }
    setBusy(false);
    setFolds(Object.fromEntries(done.map((one) => [`shelf.${one.shelf}`, true])));
    const [first] = done;
    if (first && done.length === 1) {
      dispatch({ do: "go", place: { source: first.id, folder: null, trail: [first.name] } });
    }
    if (done.length > 0) dispatch({ do: "notify", text: t.wereAdded(done.length) });
    // Whatever did not answer, or needs a choice, stays on the screen.
    const left = rows.filter((one) => !one.isDone).length - done.length;
    if (left === 0 && failed === 0) onClose();
  };

  return (
    <div className="review" ref={top} tabIndex={-1}>
      <p className="quiet">{t.text}</p>
      {grouped(rows, (one) => one.offer.institution).map(([institution, members]) => (
        <section key={institution} aria-label={institution}>
          <ShelfField
            value={shelfOf(institution)}
            onChange={(shelf) => setShelves({ ...shelves, [institution]: shelf })}
          />
          <ul>
            {members.map(({ offer, answer, found, layers, isDone }) => (
              <Row
                key={offer.key}
                offer={offer}
                way={choices[offer.key]?.way ?? 0}
                onWay={(way) => change(offer.key, { way, layers: undefined })}
                found={found}
                problem={refused[offer.key] ?? answer?.error?.message}
                onRetry={() => {
                  setRefused(({ [offer.key]: _, ...others }) => others);
                  answer?.refetch();
                }}
                isAsking={answer?.isFetching ?? true}
                isDone={isDone}
                wasKnown={!(offer.key in added)}
                layers={layers}
                onLayers={(next) => change(offer.key, { layers: next })}
                onLeaveOut={() => onLeaveOut(offer)}
              />
            ))}
          </ul>
        </section>
      ))}
      <footer>
        <button type="button" className="plain start" disabled={busy} onClick={onBack}>
          <ArrowLeft size={14} /> {t.back}
        </button>
        {waiting > 0 && (
          <span className="quiet" role="status">
            {t.waiting(waiting)}
          </span>
        )}
        {Object.keys(added).length > 0 && !busy && ready.length === 0 && waiting === 0 ? (
          <button type="button" onClick={onClose}>
            {t.done}
          </button>
        ) : (
          <button type="button" disabled={busy || ready.length === 0} onClick={addAll}>
            {busy ? t.adding : t.add(ready.length)}
          </button>
        )}
      </footer>
    </div>
  );
}

interface RowProps {
  offer: Offer;
  way: number;
  onWay: (way: number) => void;
  found: FoundService | undefined;
  problem: string | undefined;
  onRetry: () => void;
  isAsking: boolean;
  isDone: boolean;
  wasKnown: boolean;
  layers: ReadonlySet<string>;
  onLayers: (layers: ReadonlySet<string>) => void;
  onLeaveOut: () => void;
}

function Row(props: RowProps) {
  const { offer, way, onWay, found, problem, isAsking, isDone, layers, onLayers } = props;
  const { name, ways, use, terms, slow } = offer.service;
  const id = useId();
  const [open, setOpen] = useState(false);
  const count = found?.layers.length ?? 0;
  const amount = count > FEW && layers.size === 0 ? t.many(count) : t.chosen(layers.size, count);
  return (
    <li>
      <div className="review-line">
        <strong id={id}>{name}</strong>
        {ways.length > 1 && !isDone ? (
          <select
            value={way}
            aria-label={t.way(name)}
            onChange={(event) => onWay(Number(event.target.value))}
          >
            {ways.map(({ kind }, i) => (
              <option key={kind} value={i}>
                {t.ways[kind]}
              </option>
            ))}
          </select>
        ) : (
          <abbr className="kind-label" title={kinds[ways[way]?.kind ?? "wms"].about}>
            {kinds[ways[way]?.kind ?? "wms"].short}
          </abbr>
        )}
        <span className="review-state">
          {isDone ? (
            <span className="good">
              <Check size={13} /> {props.wasKnown ? t.known : en.services.directory.added}
            </span>
          ) : isAsking ? (
            <span className="quiet">
              <LoaderCircle size={13} className="turning" /> {slow ? t.askingSlow : t.asking}
            </span>
          ) : found && count === 1 ? (
            <span className="quiet">{t.one}</span>
          ) : found ? (
            <button
              type="button"
              className="text-button"
              aria-expanded={open}
              aria-label={`${amount}: ${name}`}
              onClick={() => setOpen(!open)}
            >
              {amount}
            </button>
          ) : null}
        </span>
        {!isDone && (
          <button
            type="button"
            className="icon-button"
            aria-label={t.leaveOut(name)}
            title={t.leaveOutThis}
            onClick={props.onLeaveOut}
          >
            <X size={14} />
          </button>
        )}
      </div>
      {use === "limited" && !isDone && <p className="offer-mark warn">{t.terms(terms)}</p>}
      {problem && !isAsking && !isDone && (
        <p className="bad" role="alert">
          {problem}{" "}
          <button type="button" className="text-button" onClick={props.onRetry}>
            {en.services.again}
          </button>
        </p>
      )}
      {open && found && !isDone && (
        <LayerChooser layers={found.layers} chosen={layers} onChange={onLayers} />
      )}
    </li>
  );
}
