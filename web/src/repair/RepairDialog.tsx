import { ArrowRight, File as FileIcon, TriangleAlert } from "lucide-react";
import { useState } from "react";
import type { FilesOutcome, Level } from "../api/client";
import { day, fileSize } from "../format";
import { en, number } from "../i18n/en";
import { FolderPicker } from "../sources/FolderPicker";
import { Dialog } from "../ui/Dialog";
import { useApplyTrial, useFilesNear, useRepairOne, useTrial } from "./queries";

const t = en.repair;
const LEVELS: Level[] = ["certain", "likely", "possible", "copy"];

interface Props {
  /** Files of one source, or one file. */
  source?: { id: number; name: string };
  asset?: { uid: string; name: string };
  onClose: () => void;
}

/** Finds missing files again. Shows first what would be done, and changes no file. */
export function RepairDialog({ source, asset, onClose }: Props) {
  const [everywhere, setEverywhere] = useState(true);
  const [byHand, setByHand] = useState(false);
  const [folder, setFolder] = useState("");
  const trial = useTrial();
  const found = trial.data?.files;
  const title = asset ? t.titleOne(asset.name) : t.titleMany(source?.name ?? "");
  const look = () =>
    trial.start({
      kind: "files",
      folder: everywhere ? "" : folder,
      source: source?.id,
      asset: asset?.uid,
    });
  if (byHand && asset) {
    return (
      <Dialog title={title} open onClose={onClose}>
        <ByHand asset={asset.uid} onBack={() => setByHand(false)} onDone={onClose} />
      </Dialog>
    );
  }
  if (found && trial.data) {
    return (
      <Dialog title={title} open onClose={onClose} wide>
        <Outcome
          id={trial.data.id}
          found={found}
          onBack={trial.forget}
          onByHand={asset && (() => setByHand(true))}
          onDone={onClose}
        />
      </Dialog>
    );
  }
  return (
    <Dialog title={title} open onClose={onClose}>
      <p>{t.intro}</p>
      <fieldset className="choice where">
        <legend>{t.where}</legend>
        {[true, false].map((all) => (
          <label key={String(all)}>
            <input
              type="radio"
              name="where"
              checked={everywhere === all}
              onChange={() => setEverywhere(all)}
            />
            <span>
              {all ? t.everywhere : t.inFolder}
              <small>{all ? t.everywhereHint : t.inFolderHint}</small>
            </span>
          </label>
        ))}
      </fieldset>
      {!everywhere && <FolderPicker path={folder} onChange={setFolder} />}
      {trial.problem && (
        <p className="bad" role="alert">
          {trial.problem}
        </p>
      )}
      {trial.looking && (
        <div className="progress">
          <progress aria-label={t.looking} />
          <span>{trial.seen > 0 ? t.seen(trial.seen) : t.looking}</span>
        </div>
      )}
      <footer>
        {asset && (
          <button type="button" className="plain start" onClick={() => setByHand(true)}>
            {t.byHand}
          </button>
        )}
        <button type="button" className="plain" onClick={onClose}>
          {en.cancel}
        </button>
        <button
          type="button"
          disabled={trial.looking || (!everywhere && !folder.trim())}
          onClick={look}
        >
          {t.look}
        </button>
      </footer>
    </Dialog>
  );
}

interface OutcomeProps {
  id: number;
  found: FilesOutcome;
  onBack: () => void;
  onByHand?: () => void;
  onDone: () => void;
}

function Outcome({ id, found, onBack, onByHand, onDone }: OutcomeProps) {
  const [levels, setLevels] = useState<ReadonlySet<Level>>(new Set(["certain", "likely"]));
  // Single files whose tick differs from that of their level.
  const [other, setOther] = useState<ReadonlySet<string>>(new Set());
  const apply = useApplyTrial();
  const levelOf = new Map(found.pairs.map((pair) => [pair.asset, pair.level]));
  const sizeOf = (level: Level) => found.levels[level] ?? 0;
  const changed = [...other].map((uid) => levels.has(levelOf.get(uid) ?? "copy"));
  const chosen =
    LEVELS.filter((level) => levels.has(level)).reduce((sum, level) => sum + sizeOf(level), 0) +
    changed.reduce((sum, wasOn) => sum + (wasOn ? -1 : 1), 0);
  const total = LEVELS.reduce((sum, level) => sum + sizeOf(level), 0);

  const toggleLevel = (level: Level) => {
    const next = new Set(levels);
    if (!next.delete(level)) next.add(level);
    setLevels(next);
    setOther(new Set([...other].filter((uid) => levelOf.get(uid) !== level)));
  };
  const toggle = (uid: string) => {
    const next = new Set(other);
    if (!next.delete(uid)) next.add(uid);
    setOther(next);
  };
  const submit = () => {
    const isOn = (uid: string) => levels.has(levelOf.get(uid) ?? "copy");
    apply.mutate(
      {
        id,
        levels: [...levels],
        also: [...other].filter((uid) => !isOn(uid)),
        without: [...other].filter(isOn),
      },
      { onSuccess: onDone },
    );
  };
  return (
    <>
      <p>{total > 0 ? t.found(total) : t.foundNone}</p>
      {found.moves.length > 0 && (
        <ul className="moves">
          {found.moves.slice(0, 5).map((move) => (
            <li key={`${move.old}|${move.new}`}>
              <span className="path">{move.old}</span>
              <ArrowRight size={14} />
              <span className="path">{move.new}</span>
              <span className="count">{number(move.files)}</span>
            </li>
          ))}
        </ul>
      )}
      {found.adds_source && total > 0 && <p className="hint-box">{t.addsSource(found.folder)}</p>}
      <div className="problems levels">
        {LEVELS.filter((level) => sizeOf(level) > 0).map((level) => {
          const pairs = found.pairs.filter((pair) => pair.level === level);
          return (
            <details key={level} open={total <= 12}>
              <summary>
                <label>
                  <input
                    type="checkbox"
                    checked={levels.has(level)}
                    onChange={() => toggleLevel(level)}
                  />
                  <span>
                    {t.levels[level].name} ({number(sizeOf(level))})
                    <small>{t.levels[level].why}</small>
                  </span>
                </label>
              </summary>
              <ul>
                {pairs.map((pair) => (
                  <li key={pair.asset}>
                    <label>
                      <input
                        type="checkbox"
                        checked={levels.has(level) !== other.has(pair.asset)}
                        onChange={() => toggle(pair.asset)}
                      />
                      <span>
                        <span className="path quiet">{pair.old}</span>
                        <span className="path">{pair.new}</span>
                      </span>
                    </label>
                  </li>
                ))}
              </ul>
              {pairs.length < sizeOf(level) && (
                <p className="quiet pad">{en.details.more(sizeOf(level) - pairs.length)}</p>
              )}
            </details>
          );
        })}
        {found.unfound_count > 0 && (
          <details open={total === 0 && found.unfound_count <= 12}>
            <summary>
              {t.unfound} ({number(found.unfound_count)})
            </summary>
            <ul>
              {found.unfound.map((file) => (
                <li key={file.asset}>
                  <span>
                    <span className="path">{file.path}</span>
                    <span className="quiet">{file.fits > 0 ? t.fits(file.fits) : t.nothing}</span>
                  </span>
                </li>
              ))}
            </ul>
          </details>
        )}
      </div>
      <p className="quiet">{t.promise}</p>
      <footer>
        {onByHand && (
          <button type="button" className="plain start" onClick={onByHand}>
            {t.byHand}
          </button>
        )}
        <button type="button" className="plain" onClick={onBack}>
          {t.back}
        </button>
        <button type="button" disabled={chosen === 0 || apply.isPending} onClick={submit}>
          {t.submit(chosen)}
        </button>
      </footer>
    </>
  );
}

interface ByHandProps {
  asset: string;
  onBack: () => void;
  onDone: () => void;
}

/** When nothing but the user knows which file it is. */
function ByHand({ asset, onBack, onDone }: ByHandProps) {
  const [path, setPath] = useState("");
  const repair = useRepairOne();
  return (
    <>
      <p>{t.byHandText}</p>
      <FolderPicker path={path} onChange={setPath} label={t.file}>
        {(shown) => <Files asset={asset} folder={shown} chosen={path} onChoose={setPath} />}
      </FolderPicker>
      <footer>
        <button type="button" className="plain" onClick={onBack}>
          {t.back}
        </button>
        <button
          type="button"
          disabled={!path.trim() || repair.isPending}
          onClick={() => repair.mutate({ asset, path }, { onSuccess: onDone })}
        >
          {t.submit(1)}
        </button>
      </footer>
    </>
  );
}

interface FilesProps {
  asset: string;
  folder: string;
  chosen: string;
  onChoose: (path: string) => void;
}

function Files({ asset, folder, chosen, onChoose }: FilesProps) {
  const files = useFilesNear(asset, folder).data;
  return files?.map((file) => (
    <li key={file.path}>
      <button
        type="button"
        className={file.path === chosen ? "chosen" : undefined}
        disabled={!file.fits}
        onClick={() => onChoose(file.path)}
      >
        {file.fits ? <FileIcon size={15} /> : <TriangleAlert size={15} />}
        <span className="name">{file.name}</span>
        <span className="quiet">
          {file.fits ? `${fileSize(file.size)}, ${day(file.modified_at)}` : file.format}
        </span>
      </button>
    </li>
  ));
}
