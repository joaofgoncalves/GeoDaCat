import { ArrowLeft } from "lucide-react";
import { type FormEvent, useEffect, useId, useRef, useState } from "react";
import type { FoundService, Source } from "../api/client";
import { useSources } from "../api/queries";
import { en } from "../i18n/en";
import { useAppState } from "../state/state";
import { useKeeperText } from "../system/program";
import { Dialog } from "../ui/Dialog";
import { Fold } from "../ui/Fold";
import { Directory, useBrowsing } from "./Directory";
import { ShelfField, TileFields } from "./fields";
import { allOf, firstChoice, LayerChooser } from "./LayerChooser";
import { useAddService, useFindServices } from "./queries";
import { Review } from "./Review";
import { ServiceDialog } from "./ServiceDialog";

const t = en.services.dialog;

/** Services from the directory, or any address. GeoDaCat says what answers, and the user picks the
 * layers. */
export function AddServiceDialog({ onClose }: { onClose: () => void }) {
  const id = useId();
  const [address, setAddress] = useState("");
  const [user, setUser] = useState("");
  const [password, setPassword] = useState("");
  const [known, setKnown] = useState<Source | null>(null);
  const keeper = useKeeperText();
  const find = useFindServices();
  const browsing = useBrowsing();
  const [reviewing, setReviewing] = useState(false);
  const { chosen, setChosen } = browsing;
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
  if (reviewing && chosen.size > 0) {
    return (
      <Dialog title={en.services.review.title} open onClose={onClose} wide>
        <Review
          offers={[...chosen.values()]}
          onLeaveOut={(offer) => {
            const next = new Map(chosen);
            next.delete(offer.key);
            setChosen(next);
          }}
          onBack={() => setReviewing(false)}
          onClose={onClose}
        />
      </Dialog>
    );
  }
  return (
    <Dialog title={t.title} open onClose={onClose} wide tall>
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
          <small className="quiet">{keeper}</small>
        </Fold>
      </form>
      <Directory browsing={browsing} />
      <footer className="staying">
        <span className="quiet" role="status">
          {en.services.directory.chosen(chosen.size)}
        </span>
        {chosen.size > 0 && (
          <button type="button" className="text-button" onClick={() => setChosen(new Map())}>
            {en.services.directory.chooseNone}
          </button>
        )}
        <button type="button" disabled={chosen.size === 0} onClick={() => setReviewing(true)}>
          {en.services.directory.next}
        </button>
      </footer>
    </Dialog>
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
