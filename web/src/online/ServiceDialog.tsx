import { type FormEvent, useId, useState } from "react";
import type { Service, Source } from "../api/client";
import { useChangeSource } from "../api/queries";
import { en } from "../i18n/en";
import { onRequest, ScheduleFields } from "../sources/ScheduleFields";
import { Dialog } from "../ui/Dialog";
import { Fold } from "../ui/Fold";
import { CreditField, ShelfField, TileFields } from "./AddServiceDialog";
import { allOf, LayerChooser } from "./LayerChooser";
import { useChangeService, useOffer, useService, useTouched } from "./queries";

const t = en.services.dialog;

/** Everything the user can change about a web service: name, group, layers, credit, password. */
export function ServiceDialog({ service, onClose }: { service: Source; onClose: () => void }) {
  const { data, error } = useService(service.id);
  return (
    <Dialog title={t.edit(service.name)} open onClose={onClose} wide>
      {error && <p className="bad">{error.message}</p>}
      {data && <Fields service={data} onClose={onClose} />}
    </Dialog>
  );
}

function Fields({ service, onClose }: { service: Service; onClose: () => void }) {
  const id = useId();
  const { source, options } = service;
  const isTiles = source.service === "tiles";
  const offer = useOffer(source.id, !isTiles);
  const touched = useTouched(source.id);
  const change = useChangeService();
  const changeSource = useChangeSource();
  const [name, setName] = useState(source.name);
  const [shelf, setShelf] = useState(source.shelf);
  const [credit, setCredit] = useState(options.credit ?? "");
  const [zooms, setZooms] = useState([options.from_zoom ?? 0, options.to_zoom ?? 19]);
  const [schedule, setSchedule] = useState({ ...onRequest, ...source.schedule });
  const [user, setUser] = useState(service.user);
  const [password, setPassword] = useState("");
  const [picked, setPicked] = useState<ReadonlySet<string> | null>(null);
  const [sure, setSure] = useState(false);
  const all = offer.data ? allOf(offer.data) : null;
  const before = options.layers ? new Set(options.layers) : all;
  const chosen = picked ?? before;
  // Tags, titles and places in projects go with a layer that leaves the catalogue.
  const losing = picked ? (touched ?? []).filter((one) => !picked.has(one)) : [];
  const isPending = change.isPending || changeSource.isPending;

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (losing.length > 0 && !sure) {
      setSure(true);
      return;
    }
    const isAll = picked && all && picked.size === all.size;
    await changeSource.mutateAsync({ id: source.id, schedule });
    await change.mutateAsync({
      id: source.id,
      name: name.trim() || source.name,
      shelf: shelf.trim(),
      credit: credit.trim(),
      ...(isTiles && { from_zoom: zooms[0] ?? null, to_zoom: zooms[1] ?? null }),
      ...(picked && (isAll ? { all_layers: true } : { layers: [...picked] })),
      ...(user !== service.user && { user }),
      ...(password && { password }),
    });
    onClose();
  };
  const forget = () =>
    change.mutate({ id: source.id, user: "", password: "" }, { onSuccess: () => setUser("") });
  return (
    <form onSubmit={submit} autoComplete="off">
      <p className="path">{source.path.slice(source.path.indexOf(":") + 1)}</p>
      <div className="two-columns">
        <div className="field">
          <label htmlFor={`${id}-name`}>{en.options.name}</label>
          <input
            id={`${id}-name`}
            value={name}
            required
            maxLength={200}
            onChange={(event) => setName(event.target.value)}
          />
        </div>
        <ShelfField value={shelf} onChange={setShelf} />
      </div>
      {isTiles ? (
        <TileFields credit={credit} onCredit={setCredit} zooms={zooms} onZooms={setZooms} />
      ) : (
        <>
          {offer.isPending && <p className="quiet">{en.services.asking}</p>}
          {offer.error && (
            <p className="bad" role="alert">
              {offer.error.message}
            </p>
          )}
          {offer.data && chosen && (
            <LayerChooser
              layers={offer.data}
              chosen={chosen}
              onChange={(next) => {
                setPicked(next);
                setSure(false);
              }}
            />
          )}
          <CreditField value={credit} onChange={setCredit} hint={t.creditHint} />
        </>
      )}
      <ScheduleFields
        label={t.schedule}
        hints={[t.scheduleManual, t.scheduleHint]}
        schedule={schedule}
        onChange={setSchedule}
      />
      <Fold id="service.password" className="more-options" open={false} summary={t.password}>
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
              placeholder={service.has_password ? t.kept : ""}
              autoComplete="new-password"
              onChange={(event) => setPassword(event.target.value)}
            />
          </div>
        </div>
        {service.has_password && (
          <button type="button" className="text-button" onClick={forget}>
            {t.forget}
          </button>
        )}
        {service.has_keys && <small className="quiet">{t.hasKeys}</small>}
      </Fold>
      {sure && losing.length > 0 && (
        <p className="notice" role="alert">
          {t.losing(losing.length)}
        </p>
      )}
      {change.error && (
        <p className="bad" role="alert">
          {change.error.message}
        </p>
      )}
      <footer>
        <button type="button" className="plain" onClick={onClose}>
          {en.cancel}
        </button>
        <button
          type="submit"
          className={sure && losing.length > 0 ? "danger" : undefined}
          disabled={isPending || chosen?.size === 0}
        >
          {sure && losing.length > 0 ? t.saveAnyway : en.options.save}
        </button>
      </footer>
    </form>
  );
}
