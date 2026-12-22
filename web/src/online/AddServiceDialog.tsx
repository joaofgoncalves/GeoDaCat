import { ArrowLeft, ExternalLink } from "lucide-react";
import { type FormEvent, useEffect, useId, useRef, useState } from "react";
import type { Example, FoundService, Source } from "../api/client";
import { useSources } from "../api/queries";
import { en } from "../i18n/en";
import { useAppState } from "../state/state";
import { Dialog } from "../ui/Dialog";
import { Fold } from "../ui/Fold";
import { shelvesOf } from "./choosing";
import { allOf, firstChoice, LayerChooser } from "./LayerChooser";
import { useAddService, useExamples, useFindServices } from "./queries";
import { ServiceDialog } from "./ServiceDialog";

const t = en.services.dialog;

/** One address is enough. GeoDaCat says what answers there, and the user picks the layers. */
export function AddServiceDialog({ onClose }: { onClose: () => void }) {
  const id = useId();
  const [address, setAddress] = useState("");
  const [user, setUser] = useState("");
  const [password, setPassword] = useState("");
  const [known, setKnown] = useState<Source | null>(null);
  const find = useFindServices();
  const examples = useExamples();
  const look = (where: string) => find.mutate({ address: where.trim(), user, password });
  const submit = (event: FormEvent) => {
    event.preventDefault();
    look(address);
  };
  if (known) return <ServiceDialog service={known} onClose={onClose} />;
  if (find.data) {
    return (
      <Dialog title={t.title} open onClose={onClose} wide>
        <Found
          question={{ address: address.trim(), user, password }}
          services={find.data}
          onBack={find.reset}
          onKnown={setKnown}
          onClose={onClose}
        />
      </Dialog>
    );
  }
  return (
    <Dialog title={t.title} open onClose={onClose} wide>
      <form onSubmit={submit} autoComplete="off">
        <div className="field">
          <label htmlFor={`${id}-address`}>{t.address}</label>
          <div className="joined">
            <input
              id={`${id}-address`}
              value={address}
              required
              spellCheck={false}
              placeholder="https://"
              aria-describedby={`${id}-hint`}
              onChange={(event) => setAddress(event.target.value)}
            />
            <button type="submit" disabled={find.isPending || !address.trim()}>
              {find.isPending ? t.looking : t.look}
            </button>
          </div>
          <small id={`${id}-hint`}>{t.hint}</small>
        </div>
        {find.error && (
          <p className="bad" role="alert">
            {find.error.message}
          </p>
        )}
        <Fold id="service.password" className="more-options" open={false} summary={t.needsPassword}>
          <div className="two-columns">
            <div className="field">
              <label htmlFor={`${id}-user`}>{en.database.user}</label>
              <input
                id={`${id}-user`}
                value={user}
                spellCheck={false}
                onChange={(event) => setUser(event.target.value)}
              />
            </div>
            <div className="field">
              <label htmlFor={`${id}-password`}>{en.database.password}</label>
              <input
                id={`${id}-password`}
                type="password"
                value={password}
                autoComplete="new-password"
                onChange={(event) => setPassword(event.target.value)}
              />
            </div>
          </div>
          <small className="quiet">{en.database.passwordHint}</small>
        </Fold>
      </form>
      <section className="examples" aria-labelledby={`${id}-examples`}>
        <h3 id={`${id}-examples`}>{t.examples}</h3>
        <p className="quiet">{t.examplesText}</p>
        <ul>
          {examples?.map((one) => (
            <ExampleCard
              key={one.address}
              example={one}
              isBusy={find.isPending}
              onChoose={() => {
                setAddress(one.address);
                look(one.address);
              }}
            />
          ))}
        </ul>
      </section>
    </Dialog>
  );
}

function ExampleCard({
  example,
  isBusy,
  onChoose,
}: {
  example: Example;
  isBusy: boolean;
  onChoose: () => void;
}) {
  const { name, kind, about, terms, terms_url } = example;
  return (
    <li>
      <button type="button" disabled={isBusy} onClick={onChoose}>
        <strong>{name}</strong> <abbr className="kind-label">{en.services.kinds[kind].short}</abbr>
        <span>{about}</span>
      </button>
      <a href={terms_url} target="_blank" rel="noreferrer">
        {terms} <ExternalLink size={11} />
      </a>
    </li>
  );
}

interface FoundProps {
  question: { address: string; user: string; password: string };
  services: FoundService[];
  onBack: () => void;
  onKnown: (source: Source) => void;
  onClose: () => void;
}

function Found({ question, services, onBack, onKnown, onClose }: FoundProps) {
  const id = useId();
  const sources = useSources().data;
  const [, dispatch] = useAppState();
  const add = useAddService();
  const [at, setAt] = useState(0);
  const service = services[at] as FoundService;
  const isTiles = service.kind === "tiles";
  const first = useRef<HTMLFormElement>(null);
  // The button that led here is gone, and the keyboard must not start again at the top.
  useEffect(() => first.current?.querySelector<HTMLElement>("input, button")?.focus(), []);
  const [names, setNames] = useState<Record<number, string>>({});
  const [choices, setChoices] = useState<Record<number, ReadonlySet<string>>>({});
  const [shelf, setShelf] = useState("");
  const [credit, setCredit] = useState("");
  const [zooms, setZooms] = useState([0, 19]);
  const name = names[at] ?? service.title;
  const chosen = choices[at] ?? firstChoice(service.layers);
  const known = sources?.find((one) => one.id === service.known);
  const isAll = chosen.size === allOf(service.layers).size;
  const submit = (event: FormEvent) => {
    event.preventDefault();
    add.mutate(
      {
        ...question,
        address: service.address,
        pasted: question.address, // a key in it is not in the address that was found
        kind: service.kind,
        name: name.trim(),
        shelf: shelf.trim(),
        options: {
          layers: isAll ? null : [...chosen],
          credit: credit.trim(),
          title: isTiles ? name.trim() : "",
          provider: "",
          terms: "",
          abstract: "",
          from_zoom: zooms[0] ?? 0,
          to_zoom: zooms[1] ?? 19,
        },
      },
      {
        onSuccess: (source) => {
          dispatch({
            do: "go",
            place: { source: source.id, folder: null, trail: [source.name] },
          });
          onClose();
        },
      },
    );
  };
  return (
    <form ref={first} onSubmit={submit} autoComplete="off">
      {services.length > 1 && (
        <fieldset className="kind-choice">
          <legend>{t.several}</legend>
          {services.map((one, i) => (
            <label key={one.kind + one.address} className="card-choice">
              <input
                type="radio"
                name={`${id}-kind`}
                checked={i === at}
                onChange={() => setAt(i)}
              />
              <strong>{en.services.kinds[one.kind].short}</strong>
              <small>{en.services.kinds[one.kind].about}</small>
            </label>
          ))}
        </fieldset>
      )}
      {services.length === 1 && (
        <p className="found-kind">
          <abbr className="kind-label">{en.services.kinds[service.kind].short}</abbr>{" "}
          {en.services.kinds[service.kind].about}
        </p>
      )}
      {(service.provider || service.terms) && (
        <dl className="found-facts">
          {service.provider && (
            <div>
              <dt>{t.provider}</dt>
              <dd>{service.provider}</dd>
            </div>
          )}
          {service.terms && (
            <div>
              <dt>{t.terms}</dt>
              <dd>{service.terms}</dd>
            </div>
          )}
        </dl>
      )}
      {known ? (
        <>
          <p className="notice mild">{t.known(known.name)}</p>
          <footer>
            <Back onBack={onBack} />
            <button type="button" onClick={() => onKnown(known)}>
              {t.openKnown}
            </button>
          </footer>
        </>
      ) : (
        <>
          <div className="two-columns">
            <div className="field">
              <label htmlFor={`${id}-name`}>{en.options.name}</label>
              <input
                id={`${id}-name`}
                value={name}
                required
                maxLength={200}
                onChange={(event) => setNames({ ...names, [at]: event.target.value })}
              />
            </div>
            <ShelfField value={shelf} onChange={setShelf} />
          </div>
          {isTiles ? (
            <TileFields credit={credit} onCredit={setCredit} zooms={zooms} onZooms={setZooms} />
          ) : (
            <LayerChooser
              key={at}
              layers={service.layers}
              chosen={chosen}
              onChange={(next) => setChoices({ ...choices, [at]: next })}
            />
          )}
          {add.error && (
            <p className="bad" role="alert">
              {add.error.message}
            </p>
          )}
          <footer>
            <Back onBack={onBack} />
            <button type="submit" disabled={add.isPending || chosen.size === 0}>
              {add.isPending ? en.database.trying : t.submit(chosen.size)}
            </button>
          </footer>
        </>
      )}
    </form>
  );
}

const Back = ({ onBack }: { onBack: () => void }) => (
  <button type="button" className="plain start" onClick={onBack}>
    <ArrowLeft size={14} /> {t.back}
  </button>
);

export function ShelfField({ value, onChange }: { value: string; onChange: (v: string) => void }) {
  const id = useId();
  const shelves = shelvesOf(useSources().data);
  return (
    <div className="field">
      <label htmlFor={id}>{en.services.shelf.field}</label>
      <input
        id={id}
        value={value}
        list={`${id}-list`}
        maxLength={100}
        placeholder={en.services.shelf.none}
        onChange={(event) => onChange(event.target.value)}
      />
      <datalist id={`${id}-list`}>
        {shelves.map((one) => (
          <option key={one} value={one} />
        ))}
      </datalist>
    </div>
  );
}

/** Map tiles cannot say by themselves who made them and how far they go. */
export function TileFields({
  credit,
  onCredit,
  zooms,
  onZooms,
}: {
  credit: string;
  onCredit: (credit: string) => void;
  zooms: number[];
  onZooms: (zooms: number[]) => void;
}) {
  const id = useId();
  const [from = 0, to = 19] = zooms;
  const zoom = (which: "from" | "to", value: number, set: (value: number) => void) => (
    <div className="field">
      <label htmlFor={`${id}-${which}`}>{t.zoom[which]}</label>
      <input
        id={`${id}-${which}`}
        type="number"
        min={0}
        max={24}
        required
        value={Number.isNaN(value) ? "" : value}
        onChange={(event) => set(event.target.valueAsNumber)}
      />
    </div>
  );
  return (
    <>
      <CreditField value={credit} onChange={onCredit} hint={t.creditOfTiles} />
      <div className="two-columns">
        {zoom("from", from, (value) => onZooms([value, to]))}
        {zoom("to", to, (value) => onZooms([from, value]))}
      </div>
    </>
  );
}

export function CreditField({
  value,
  onChange,
  hint,
}: {
  value: string;
  onChange: (credit: string) => void;
  hint: string;
}) {
  const id = useId();
  return (
    <div className="field">
      <label htmlFor={id}>{t.credit}</label>
      <input
        id={id}
        value={value}
        maxLength={500}
        onChange={(event) => onChange(event.target.value)}
      />
      <small>{hint}</small>
    </div>
  );
}
