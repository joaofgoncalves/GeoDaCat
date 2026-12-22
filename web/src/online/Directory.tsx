import { ChevronRight, ExternalLink, Info, LayoutGrid, List, Search } from "lucide-react";
import { type ReactNode, useId, useMemo, useState } from "react";
import { useSources } from "../api/queries";
import { day } from "../format";
import { en, number } from "../i18n/en";
import { stored } from "../ui/stored";
import {
  type Branch,
  isAdded,
  matchingOffers,
  type Offer,
  offersOf,
  type Theme,
  themesIn,
  treeOf,
} from "./offers";
import { useDirectory } from "./queries";

const t = en.services.directory;
const kinds = en.services.kinds;
const view = stored<"list" | "cards">("geodacat.directory", "list");
const OPENS = 120; // so many finds are shown at once; of more, only their groups
const START = "start";

/** What somebody has typed, opened and ticked. Kept while the next step is on the screen. */
export function useBrowsing() {
  const [text, setText] = useState("");
  const [theme, setTheme] = useState<Theme | "">("");
  const [folds, setFolds] = useState<Record<string, boolean>>({});
  const [chosen, setChosen] = useState<ReadonlyMap<string, Offer>>(new Map());
  return { text, setText, theme, setTheme, folds, setFolds, chosen, setChosen };
}
export type Browsing = ReturnType<typeof useBrowsing>;

/** Services of institutions, to tick. */
export function Directory({ browsing }: { browsing: Browsing }) {
  const { text, setText, theme, setTheme, folds, setFolds, chosen, setChosen } = browsing;
  const id = useId();
  const directory = useDirectory();
  const look = view.use();
  const offers = useMemo(
    () => (directory ? offersOf(directory, t.themes, kinds) : []),
    [directory],
  );
  const themes = useMemo(() => themesIn(offers), [offers]);
  const found = useMemo(() => matchingOffers(offers, text, theme), [offers, text, theme]);
  const tree = useMemo(() => treeOf(found), [found]);
  const isSearching = text.trim() !== "" || theme !== "";
  const opens = isSearching && found.length <= OPENS;
  // What was opened by hand while searching does not stay open afterwards, and the other way.
  const at = (key: string) => (isSearching ? `?${key}` : key);
  const isNew = useSources().data?.some((one) => one.service) === false;
  const isOpen = (key: string) => folds[at(key)] ?? (key === START ? isNew : opens);
  const fold = (key: string) => setFolds({ ...folds, [at(key)]: !isOpen(key) });
  const tick = (offer: Offer) => {
    const next = new Map(chosen);
    if (!next.delete(offer.key)) next.set(offer.key, offer);
    setChosen(next);
  };
  const list = (some: Offer[], isMixed = false) => (
    <ul className={look === "cards" ? "listed cards" : "listed"}>
      {some.map((offer) => (
        <OfferItem
          key={offer.key}
          offer={offer}
          isCard={look === "cards"}
          isMixed={isMixed}
          isChosen={chosen.has(offer.key)}
          onTick={() => tick(offer)}
        />
      ))}
    </ul>
  );
  const branch = (one: Branch): ReactNode => (
    <BranchItem key={one.key} branch={one} open={isOpen(one.key)} onToggle={() => fold(one.key)}>
      {one.branches.length > 0 ? (
        <ul>{one.branches.map(branch)}</ul>
      ) : (
        list(one.offers, one.key === START)
      )}
    </BranchItem>
  );
  const start = offers.filter((one) => one.service.start);
  return (
    <section className="directory" aria-labelledby={`${id}-title`}>
      <h3 id={`${id}-title`}>{t.title}</h3>
      <div className="chooser-tools">
        <label className="search-field">
          <Search size={13} />
          <input
            type="search"
            value={text}
            placeholder={t.search(offers.length)}
            aria-label={t.searchLabel}
            onChange={(event) => setText(event.target.value)}
          />
        </label>
        <select
          value={theme}
          aria-label={t.theme}
          onChange={(event) => setTheme(event.target.value as Theme | "")}
        >
          <option value="">{t.allThemes}</option>
          {(Object.keys(t.themes) as Theme[])
            .filter((one) => themes.has(one))
            .map((one) => (
              <option key={one} value={one}>
                {t.themes[one]} ({number(themes.get(one) ?? 0)})
              </option>
            ))}
        </select>
        <fieldset className="view-choice">
          <legend className="hidden">{t.view}</legend>
          {(["list", "cards"] as const).map((one) => (
            <button
              key={one}
              type="button"
              className="toggle"
              aria-pressed={look === one}
              onClick={() => view.set(one)}
            >
              {one === "list" ? <List size={14} /> : <LayoutGrid size={14} />} {t[one]}
            </button>
          ))}
        </fieldset>
      </div>
      <div className="directory-list">
        {!isSearching && start.length > 0 && (
          <ul>
            {branch({
              key: START,
              name: t.start,
              count: start.length,
              branches: [],
              offers: start,
            })}
          </ul>
        )}
        {tree.map(({ region, branches }) => (
          <section key={region} aria-label={region}>
            <h4>{region}</h4>
            <ul>{branches.map(branch)}</ul>
          </section>
        ))}
        {directory && found.length === 0 && <p className="quiet pad">{t.none}</p>}
      </div>
      {isSearching && (
        <p className="hidden" role="status">
          {t.found(found.length)}
        </p>
      )}
    </section>
  );
}

function BranchItem({
  branch,
  open,
  onToggle,
  children,
}: {
  branch: Branch;
  open: boolean;
  onToggle: () => void;
  children: ReactNode;
}) {
  return (
    <li className="branch">
      <button type="button" className="branch-head" aria-expanded={open} onClick={onToggle}>
        <ChevronRight size={14} />
        <strong>{branch.name}</strong>
        <span className="note">{branch.note}</span>
        <span className="count">{number(branch.count)}</span>
      </button>
      {open && children}
    </li>
  );
}

function OfferItem({
  offer,
  isCard,
  isMixed,
  isChosen,
  onTick,
}: {
  offer: Offer;
  isCard: boolean;
  /** Among services of others, so that it says whose it is. */
  isMixed: boolean;
  isChosen: boolean;
  onTick: () => void;
}) {
  const id = useId();
  const [open, setOpen] = useState(false);
  const { service } = offer;
  const added = isAdded(offer);
  const { name, original, about, area, terms, terms_url } = service;
  const more = [isMixed ? offer.institution : "", original === name ? "" : original, about]
    .filter(Boolean)
    .join(" · ");
  return (
    <li className={added ? "listed-one added" : "listed-one"}>
      <label title={isCard ? undefined : more || undefined}>
        <input
          type="checkbox"
          checked={isChosen || added}
          disabled={added}
          aria-describedby={more ? `${id}-more` : undefined}
          onChange={onTick}
        />
        <span className="name">{name}</span>
        {more && <small id={`${id}-more`}>{more}</small>}
      </label>
      <span className="offer-marks">
        {added && <span className="tag">{t.added}</span>}
        <Marks service={service} />
        {service.ways.map(({ kind }) => (
          <abbr key={kind} className="kind-label" title={kinds[kind].about}>
            {kinds[kind].short}
          </abbr>
        ))}
      </span>
      <button
        type="button"
        className="icon-button"
        aria-expanded={open}
        aria-label={t.about(name)}
        title={t.aboutThis}
        onClick={() => setOpen(!open)}
      >
        <Info size={14} />
      </button>
      {open && (
        <dl className="offer-facts">
          {original && (
            <div>
              <dt>{t.original}</dt>
              <dd>{original}</dd>
            </div>
          )}
          <div>
            <dt>{t.area}</dt>
            <dd>{area}</dd>
          </div>
          <div>
            <dt>{en.services.dialog.terms}</dt>
            <dd>
              {terms_url ? (
                <a href={terms_url} target="_blank" rel="noreferrer">
                  {terms} <ExternalLink size={11} />
                </a>
              ) : (
                terms
              )}
            </dd>
          </div>
          {service.zoom_in && (
            <div>
              <dt>{t.note}</dt>
              <dd>{t.zoomIn}</dd>
            </div>
          )}
          {service.ways.map(({ kind, address }) => (
            <div key={kind}>
              <dt>{kinds[kind].short}</dt>
              <dd className="path">{address}</dd>
            </div>
          ))}
          <div>
            <dt>{t.checked}</dt>
            <dd>{service.silent ? t.wasSilent(day(service.checked)) : day(service.checked)}</dd>
          </div>
        </dl>
      )}
    </li>
  );
}

/** What one should know before choosing. */
function Marks({ service }: { service: Offer["service"] }) {
  const { use, silent, slow, terms } = service;
  return (
    <>
      {use === "limited" && (
        <span className="offer-mark warn" title={terms}>
          {t.limited}
        </span>
      )}
      {use === "unstated" && (
        <span className="offer-mark" title={terms}>
          {t.unstated}
        </span>
      )}
      {silent && <span className="offer-mark warn">{t.silent}</span>}
      {slow && !silent && <span className="offer-mark">{t.slow}</span>}
    </>
  );
}
