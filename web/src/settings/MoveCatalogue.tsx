import { useMutation } from "@tanstack/react-query";
import { TriangleAlert } from "lucide-react";
import { useEffect, useId, useState } from "react";
import { api, unwrap, type Verdict } from "../api/client";
import { fileSize } from "../format";
import { en, number } from "../i18n/en";
import { FolderPicker } from "../sources/FolderPicker";
import { Dialog } from "../ui/Dialog";
import { useCataloguePlace, useMoveCatalogue } from "./place";

const t = en.catalogue;

interface Props {
  /** Without one, the user chooses it here. */
  folder?: string;
  onClose: () => void;
}

/** Looks at the folder first, and says what speaks against it before anything happens. */
export function MoveCatalogue({ folder: given, onClose }: Props) {
  const [folder, setFolder] = useState(given ?? "");
  const place = useCataloguePlace().data;
  const isAway = place?.is_away ?? false;
  const judge = useMutation({
    mutationFn: (path: string) =>
      unwrap(api.POST("/api/catalogue/place/judge", { body: { folder: path } })),
  });
  const { mutate } = judge;
  useEffect(() => {
    if (given) mutate(given);
  }, [given, mutate]);
  const verdict = judge.data;
  // While the present one is away there is nothing to move, only another one to use.
  const refusal = verdict?.refusal ?? (verdict && isAway && !verdict.there ? t.noneThere : null);
  const title = isAway ? t.findTitle : given ? t.backTitle : t.title;
  if (verdict && !refusal)
    return (
      <Dialog title={title} open onClose={onClose}>
        <Decision
          verdict={verdict}
          from={place?.folder ?? ""}
          isUsual={given !== undefined}
          isAway={isAway}
          onBack={given ? onClose : judge.reset}
          onStarted={onClose}
        />
      </Dialog>
    );
  return (
    <Dialog title={title} open onClose={onClose}>
      <div className="decision">
        {!given && <p>{isAway ? t.findText : t.choose}</p>}
        {!given && (
          <FolderPicker
            path={folder}
            label={t.which}
            isLocal
            onChange={(path) => {
              setFolder(path);
              judge.reset();
            }}
          />
        )}
        {(refusal || judge.error) && (
          <div className="notice" role="alert">
            <TriangleAlert size={16} />
            <div>
              {refusal ?? judge.error?.message}
              {verdict && verdict.needed > verdict.free && verdict.free > 0 && (
                <p>{t.room(fileSize(verdict.needed), fileSize(verdict.free))}</p>
              )}
            </div>
          </div>
        )}
        <footer>
          <button type="button" className="plain" onClick={onClose}>
            {en.cancel}
          </button>
          {!given && (
            <button
              type="button"
              disabled={!folder.trim() || judge.isPending}
              onClick={() => mutate(folder)}
            >
              {judge.isPending ? t.looking : t.next}
            </button>
          )}
        </footer>
      </div>
    </Dialog>
  );
}

interface DecisionProps {
  verdict: Verdict;
  from: string;
  isUsual: boolean;
  isAway: boolean;
  onBack: () => void;
  onStarted: () => void;
}

function Decision({ verdict, from, isUsual, isAway, onBack, onStarted }: DecisionProps) {
  const id = useId();
  const [hasRead, setRead] = useState(false);
  const move = useMoveCatalogue();
  const { there, risks } = verdict;
  // Back in the usual folder there is nothing to look out for.
  const mustRead = !there && !isUsual;
  const go = () =>
    move.mutate({ folder: verdict.folder, how: there ? "use" : "move" }, { onSuccess: onStarted });
  return (
    <div className="decision">
      <ul className="moves">
        <li>
          <span className="path">{from}</span>
          <span aria-hidden="true">→</span>
          <span className="path">{verdict.folder}</span>
        </li>
      </ul>
      {there ? (
        <>
          <p>{t.there(number(there.sources), number(there.datasets), number(there.projects))}</p>
          <p>{isAway ? t.useAway : t.use(from)}</p>
        </>
      ) : (
        <p>
          {t.room(fileSize(verdict.needed), fileSize(verdict.free))}
          {verdict.is_new && ` ${t.isNew}`}
        </p>
      )}
      {risks.map((risk) => (
        <div key={risk} className="notice">
          <TriangleAlert size={16} />
          <div>{t.risks[risk]}</div>
        </div>
      ))}
      {!there && (
        <section>
          <h3>{t.know}</h3>
          <ul className="points">
            {(isUsual ? t.points.slice(0, 2) : t.points).map((line) => (
              <li key={line}>{line}</li>
            ))}
          </ul>
        </section>
      )}
      {mustRead && (
        <label className="check" htmlFor={`${id}-read`}>
          <input
            id={`${id}-read`}
            type="checkbox"
            checked={hasRead}
            onChange={(event) => setRead(event.target.checked)}
          />
          {t.read}
        </label>
      )}
      {move.error && (
        <p className="bad" role="alert">
          {move.error.message}
        </p>
      )}
      <footer>
        <button type="button" className="plain" onClick={onBack} disabled={move.isPending}>
          {isUsual ? en.cancel : en.repair.back}
        </button>
        <button type="button" disabled={(mustRead && !hasRead) || move.isPending} onClick={go}>
          {there ? t.useSubmit : t.submit}
        </button>
      </footer>
    </div>
  );
}
