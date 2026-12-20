import { CornerLeftUp, Folder, HardDrive } from "lucide-react";
import { type ReactNode, useEffect, useId, useState } from "react";
import { useBrowse } from "../api/queries";
import { en } from "../i18n/en";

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
  /** Told the name of the cloud drive that the open folder is on. */
  onCloud?: (drive: string | null) => void;
}

/** A path that can be typed, pasted or put together by walking through the folders. */
export function FolderPicker(props: Props) {
  const { path, onChange, label = t.path, children, start = "", autoFocus = true } = props;
  const id = useId();
  const [shown, setShown] = useState(start);
  const places = useBrowse(shown, true);
  const { onCloud } = props;
  const cloud = places.data?.cloud ?? null;
  useEffect(() => onCloud?.(cloud), [cloud, onCloud]);
  const open = (next: string) => {
    setShown(next);
    onChange(next);
  };
  return (
    <>
      <div className="field">
        <label htmlFor={`${id}-path`}>{label}</label>
        <input
          id={`${id}-path`}
          value={path}
          placeholder={t.example}
          spellCheck={false}
          autoComplete="off"
          // biome-ignore lint/a11y/noAutofocus: the dialog was opened to fill in this field
          autoFocus={autoFocus}
          onChange={(event) => onChange(event.target.value)}
        />
      </div>
      <div className="picker">
        <div className="picker-head">
          <button
            type="button"
            className="icon-button"
            aria-label={t.up}
            title={t.up}
            disabled={places.data?.parent == null}
            onClick={() => open(places.data?.parent ?? "")}
          >
            <CornerLeftUp size={15} />
          </button>
          <span>{places.data?.path || t.places}</span>
        </div>
        <ul>
          {places.data?.folders.map((place) => (
            <li key={place.path}>
              <button type="button" onClick={() => open(place.path)}>
                {places.data.path ? <Folder size={15} /> : <HardDrive size={15} />}
                {place.name}
              </button>
            </li>
          ))}
          {places.data?.folders.length === 0 && !children && <li className="quiet">{t.none}</li>}
          {children?.(places.data?.path ?? "")}
        </ul>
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
