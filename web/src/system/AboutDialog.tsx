import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, unwrap } from "../api/client";
import { en, when } from "../i18n/en";
import { useAccess } from "../network/access";
import { Dialog } from "../ui/Dialog";
import { SystemCheck } from "./SystemCheck";

const t = en.about;

export function useUpdates() {
  return useQuery({
    queryKey: ["updates"],
    queryFn: () => unwrap(api.GET("/api/updates")),
    refetchInterval: 3_600_000,
  });
}

export function AboutDialog({ onClose }: { onClose: () => void }) {
  const updates = useUpdates().data;
  return (
    <Dialog title={t.title} open onClose={onClose}>
      <div className="about">
        <img src="/icon.svg" alt="" width={56} height={56} />
        <div>
          <p className="product">{en.app}</p>
          <p>{en.fullName}</p>
          <p className="quiet">
            {en.status.version} {updates?.version}
          </p>
        </div>
      </div>
      <h3>{t.makers.title}</h3>
      <dl className="makers">
        {t.makers.people.map(({ part, names }) => (
          <div key={part}>
            <dt>{part}</dt>
            <dd>{names}</dd>
          </div>
        ))}
      </dl>
      {updates?.possible && <Updates />}
      <h3>{en.system.title}</h3>
      <SystemCheck />
      <p className="quiet credits">{t.licence}</p>
    </Dialog>
  );
}

function Updates() {
  const { is_host } = useAccess();
  const client = useQueryClient();
  const state = useUpdates().data;
  const done = { onSuccess: () => client.invalidateQueries({ queryKey: ["updates"] }) };
  const look = useMutation({
    mutationFn: () => unwrap(api.POST("/api/updates/look")),
    ...done,
  });
  const change = useMutation({
    mutationFn: (on: boolean) => unwrap(api.PUT("/api/updates", { body: { look: on } })),
    ...done,
  });
  if (!state) return null;
  return (
    <section className="updates">
      <h3>{t.updates}</h3>
      <p aria-live="polite">
        {state.is_newer && state.newest
          ? t.newer(state.newest)
          : (state.problem ?? (state.looked_at ? t.newest(when(state.looked_at)) : t.never))}{" "}
        {state.is_newer && state.page && (
          <a href={state.page} target="_blank" rel="noreferrer">
            {t.get}
          </a>
        )}
      </p>
      {is_host && (
        <>
          <label className="check">
            <input
              type="checkbox"
              checked={state.look}
              onChange={(event) => change.mutate(event.target.checked)}
            />
            {t.byItself}
          </label>
          <p className="quiet">{t.privacy}</p>
          <button
            type="button"
            className="plain"
            disabled={look.isPending}
            onClick={() => look.mutate()}
          >
            {look.isPending ? t.looking : t.look}
          </button>
        </>
      )}
    </section>
  );
}
