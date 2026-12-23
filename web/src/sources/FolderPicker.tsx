import { CornerLeftUp, Folder, HardDrive, Monitor, Network, Server } from "lucide-react";
import { type ReactNode, useEffect, useId, useState } from "react";
import type { Places } from "../api/client";
import { useBrowse, useComputers, useOpenInExplorer } from "../api/queries";
import { en } from "../i18n/en";
import { useAccess } from "../network/access";
import { useWords } from "../network/system";
import { computerOf, isComputer, isNetwork, NETWORK, pathOfComputer } from "./networkPath";

const t = en.add;

interface Props {
  path: string;
  onChange: (path: string) => void;
  label?: string;
  /** Shown in place of the list of folders, for example the files in the open one. */
  children?: (shown: string) => ReactNode;
  /** Where to begin. */
  start?: string;
  autoFocus?: boolean;
  /** Only folders of this computer make sense. */
  isLocal?: boolean;
  /** Told the name of the cloud drive that the open folder is on. */
  onCloud?: (drive: string | null) => void;
}

/** A path that can be typed, pasted or put together by walking through the folders. */
export function FolderPicker(props: Props) {
  const { path, onChange, label = t.path, children, start = "", autoFocus = true } = props;
  const { isLocal = false } = props;
  const id = useId();
  const words = useWords();
  const [shown, setShown] = useState(start);
  const places = useBrowse(shown, true);
  const { onCloud } = props;
  const cloud = places.data?.cloud ?? null;
  useEffect(() => onCloud?.(cloud), [cloud, onCloud]);
  // While another place is being asked, the old one must not look like its answer.
  const isCurrent = !places.isPlaceholderData && places.data !== undefined && !places.error;
  const isEmpty = places.data?.folders.length === 0 && !places.data.sign_in;
  const open = (next: string) => {
    setShown(next);
    // The network and a computer are no folders, so they cannot be added.
    onChange(next === NETWORK || isComputer(next) ? "" : next);
  };
  return (
    <>
      <div className="field">
        <label htmlFor={`${id}-path`}>{label}</label>
        <input
          id={`${id}-path`}
          value={path}
          placeholder={words.folder}
          spellCheck={false}
          autoComplete="off"
          // biome-ignore lint/a11y/noAutofocus: the dialog was opened to fill in this field
          autoFocus={autoFocus}
          onChange={(event) => onChange(event.target.value)}
        />
      </div>
      <div className="picker">
        <div className="picker-head">
          <fieldset className="segments">
            <legend className="hidden">{t.where}</legend>
            <button
              type="button"
              className="toggle"
              aria-pressed={!isNetwork(shown)}
              onClick={() => open("")}
            >
              <Monitor size={14} /> {t.places}
            </button>
            {!isLocal && (
              <button
                type="button"
                className="toggle"
                aria-pressed={isNetwork(shown)}
                onClick={() => open(NETWORK)}
              >
                <Network size={14} /> {t.network}
              </button>
            )}
          </fieldset>
          {shown !== "" && shown !== NETWORK && (
            <>
              <button
                type="button"
                className="icon-button"
                aria-label={t.up}
                title={t.up}
                onClick={() => open(places.data?.parent ?? (isNetwork(shown) ? NETWORK : ""))}
              >
                <CornerLeftUp size={15} />
              </button>
              <span>{shown}</span>
            </>
          )}
        </div>
        {shown === NETWORK ? (
          <NetworkPlaces known={isCurrent ? places.data?.folders : undefined} onOpen={open} />
        ) : (
          <ul aria-busy={!isCurrent}>
            {!isCurrent && !places.error && (
              <li className="quiet">{isNetwork(shown) ? t.asking(computerOf(shown)) : ""}</li>
            )}
            {isCurrent &&
              places.data?.folders.map((place) => (
                <Line key={place.path} place={place} isTop={!shown} onOpen={open} />
              ))}
            {isCurrent && places.data?.sign_in && (
              <SignIn path={shown} onAgain={() => places.refetch()} />
            )}
            {isCurrent && isEmpty && !children && (
              <li className="quiet">{isComputer(shown) ? t.noShares : t.none}</li>
            )}
            {isCurrent && children?.(places.data?.path ?? "")}
          </ul>
        )}
      </div>
      {places.error && (
        <p className="bad" role="alert">
          {places.error.message}
        </p>
      )}
      {cloud && onCloud && <p className="hint-box">{en.listOnly.cloud(cloud)}</p>}
    </>
  );
}

type Place = Places["folders"][number];

function Line({
  place,
  isTop,
  onOpen,
}: {
  place: Place;
  isTop?: boolean;
  onOpen: (path: string) => void;
}) {
  const Icon = isComputer(place.path) ? Server : isTop ? HardDrive : Folder;
  return (
    <li>
      <button type="button" title={place.path} onClick={() => onOpen(place.path)}>
        <Icon size={15} />
        <span className="name">{place.name}</span>
        {place.about && <span className="quiet">{t.about[place.about]}</span>}
      </button>
    </li>
  );
}

/** Places that are known, then what the system finds, then a field for all that hides itself. */
function NetworkPlaces({
  known,
  onOpen,
}: {
  known: Place[] | undefined;
  onOpen: (path: string) => void;
}) {
  const id = useId();
  const words = useWords();
  const computers = useComputers(true);
  const [name, setName] = useState("");
  const path = pathOfComputer(name);
  const found = computers.data?.folders ?? [];
  return (
    <div className="picker-network">
      {known && known.length > 0 && (
        <>
          <h3>{t.known}</h3>
          <ul>
            {known.map((place) => (
              <Line key={place.path} place={place} onOpen={onOpen} />
            ))}
          </ul>
        </>
      )}
      <div className="picker-title">
        <h3>{t.computers}</h3>
        {!computers.isFetching && (
          <button type="button" className="text-button" onClick={() => computers.refetch()}>
            {t.lookAgain}
          </button>
        )}
      </div>
      <p className="quiet" aria-live="polite">
        {computers.isFetching
          ? t.looking
          : (computers.error?.message ?? (found.length === 0 ? words.noComputers : ""))}
      </p>
      <ul>
        {found.map((place) => (
          <Line key={place.path} place={place} onOpen={onOpen} />
        ))}
      </ul>
      <div className="picker-computer">
        <input
          id={id}
          aria-label={t.computer}
          value={name}
          placeholder={t.computerExample}
          spellCheck={false}
          autoComplete="off"
          onChange={(event) => setName(event.target.value)}
          onKeyDown={(event) => {
            if (event.key !== "Enter") return;
            event.preventDefault(); // it would send the form around it
            if (path) onOpen(path);
          }}
        />
        <button type="button" className="plain" disabled={!path} onClick={() => onOpen(path)}>
          {t.openComputer}
        </button>
      </div>
    </div>
  );
}

/** The system asks for names and passwords of other computers, never this program. */
function SignIn({ path, onAgain }: { path: string; onAgain: () => void }) {
  const { is_host } = useAccess();
  const explorer = useOpenInExplorer();
  const words = useWords();
  const name = computerOf(path);
  return (
    <li className="sign-in">
      <p>{is_host ? words.signIn(name) : t.signInThere(name)}</p>
      {is_host && (
        <button type="button" className="plain" onClick={() => explorer.mutate(path)}>
          {words.openFolder}
        </button>
      )}
      <button type="button" className="plain" onClick={onAgain}>
        {t.tryAgain}
      </button>
    </li>
  );
}
