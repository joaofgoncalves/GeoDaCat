import { useMutation, useQuery } from "@tanstack/react-query";
import {
  CircleCheck,
  Copy,
  FolderInput,
  FolderOpen,
  Stethoscope,
  TriangleAlert,
  Undo2,
} from "lucide-react";
import { useState } from "react";
import { api, type CataloguePlace, unwrap } from "../api/client";
import { fileSize } from "../format";
import { en } from "../i18n/en";
import { useWords } from "../network/system";
import { useAppState } from "../state/state";
import { copyText } from "../ui/copy";
import { Problem } from "../ui/Problem";
import { MoveCatalogue } from "./MoveCatalogue";
import { openSettings } from "./open";
import { isMoving, useCataloguePlace } from "./place";

const t = en.catalogue;

/** Where the catalogue lies, how large it is, whether it is sound, and moving it. */
export function Catalogue() {
  const { data, error } = useCataloguePlace();
  const [target, setTarget] = useState<{ folder?: string } | null>(null);
  return (
    <>
      <p>{t.text}</p>
      <Problem error={error} />
      {data && <Folder place={data} />}
      {data && isMoving(data) && <Moving move={data.move} />}
      {data && !data.problem && !isMoving(data) && (
        <>
          <Size />
          <Check />
          <section>
            <h3>{t.moving}</h3>
            <p>{t.movingText}</p>
            <div className="actions">
              <button type="button" className="plain" onClick={() => setTarget({})}>
                <FolderInput size={15} /> {t.move}
              </button>
              {!data.is_usual && (
                <button
                  type="button"
                  className="plain"
                  onClick={() => setTarget({ folder: data.usual })}
                >
                  <Undo2 size={15} /> {t.back}
                </button>
              )}
            </div>
          </section>
        </>
      )}
      {target && <MoveCatalogue folder={target.folder} onClose={() => setTarget(null)} />}
    </>
  );
}

function Folder({ place }: { place: CataloguePlace }) {
  const words = useWords();
  const [, dispatch] = useAppState();
  const show = useMutation({
    mutationFn: () => unwrap(api.POST("/api/catalogue/place/show")),
    onError: (error) => dispatch({ do: "notify", text: error.message, bad: true }),
  });
  const { folder, free } = place;
  return (
    <section>
      <h3>{t.where}</h3>
      {folder && <p className="path place-path">{folder}</p>}
      <p className="quiet">
        {place.is_usual ? t.usual : t.moved(place.usual)}
        {typeof free === "number" && ` ${t.drive(place.drive, fileSize(free), place.can_leave)}`}
      </p>
      {place.problem && (
        <div className="notice">
          <TriangleAlert size={16} />
          <div>{place.problem}</div>
        </div>
      )}
      {folder && (
        <div className="actions">
          <button
            type="button"
            disabled={place.is_away || show.isPending}
            onClick={() => show.mutate()}
          >
            <FolderOpen size={15} /> {words.openFolder}
          </button>
          <button
            type="button"
            className="plain"
            onClick={() => copyText(folder).then(() => dispatch({ do: "notify", text: t.copied }))}
          >
            <Copy size={14} /> {t.copy}
          </button>
        </div>
      )}
      {place.left.length > 0 && (
        <div className="notice mild">
          <TriangleAlert size={16} />
          <div>
            {t.left}
            <ul className="paths-list">
              {place.left.map((file) => (
                <li key={file} className="path">
                  {file}
                </li>
              ))}
            </ul>
          </div>
        </div>
      )}
    </section>
  );
}

function Size() {
  const { data, error } = useQuery({
    queryKey: ["place", "size"],
    queryFn: () => unwrap(api.GET("/api/catalogue/place/size")),
    gcTime: 0, // always what it is now
  });
  const total = data?.reduce((sum, part) => sum + part.size, 0) ?? 0;
  return (
    <section aria-busy={!data && !error}>
      <h3>{t.size}</h3>
      <Problem error={error} />
      {!data && !error && <p className="quiet">{t.measuring}</p>}
      {data && (
        <dl className="counted single">
          {data
            .filter((part) => part.size > 0)
            .map((part) => (
              <div key={part.kind}>
                <dt>
                  {t.parts[part.kind]}
                  {part.kind !== "catalogue" && ` (${t.files(part.files)})`}
                </dt>
                <dd>{fileSize(part.size)}</dd>
              </div>
            ))}
          <div className="total">
            <dt>{t.total}</dt>
            <dd>{fileSize(total)}</dd>
          </div>
        </dl>
      )}
    </section>
  );
}

function Check() {
  const check = useMutation({
    mutationFn: () => unwrap(api.POST("/api/catalogue/place/check")),
  });
  const faults = check.data?.faults;
  return (
    <section>
      <h3>{t.health}</h3>
      <p>{t.healthText}</p>
      <button
        type="button"
        className="plain"
        disabled={check.isPending}
        onClick={() => check.mutate()}
      >
        <Stethoscope size={15} /> {check.isPending ? t.checking : t.check}
      </button>
      <div role="status">
        {faults?.length === 0 && (
          <p className="good with-icon sound">
            <CircleCheck size={16} /> {t.sound}
          </p>
        )}
      </div>
      <Problem error={check.error} />
      {faults && faults.length > 0 && (
        <div className="notice" role="alert">
          <TriangleAlert size={16} />
          <div>
            {t.faulty}{" "}
            <button type="button" className="text-button" onClick={() => openSettings("backups")}>
              {t.toBackups}
            </button>
            <ul className="paths-list">
              {faults.map((fault, index) => (
                <li key={index}>{fault}</li>
              ))}
            </ul>
          </div>
        </div>
      )}
    </section>
  );
}

function Moving({ move }: { move: CataloguePlace["move"] }) {
  const cancel = useMutation({
    mutationFn: () => unwrap(api.POST("/api/catalogue/place/cancel")),
  });
  if (!move) return null;
  const { stage, done, total } = move;
  const isCopying = stage === "copying" && total > 0;
  return (
    <section>
      <h3>{t.moving}</h3>
      <p>{t.nobody}</p>
      <div className="progress">
        <progress
          aria-label={t.stages[stage]}
          max={isCopying ? total : undefined}
          value={isCopying ? done : undefined}
        />
        <span role="status">{t.stages[stage]}</span>
        {isCopying && <span>{t.progress(fileSize(done), fileSize(total))}</span>}
      </div>
      {stage !== "opening" && (
        <button
          type="button"
          className="plain"
          disabled={cancel.isPending || cancel.isSuccess}
          onClick={() => cancel.mutate()}
        >
          {cancel.isPending || cancel.isSuccess ? t.cancelling : t.cancel}
        </button>
      )}
    </section>
  );
}
