import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { api, unwrap } from "../api/client";
import { en } from "../i18n/en";
import { useAccess } from "../network/access";
import type { Layer, MapDocument } from "./document";

const t = en.composer.personal;
export function Remember({ layer }: { layer: Extract<Layer, { dataset: string }> }) {
  const { may_change } = useAccess();
  const client = useQueryClient();
  const params = { path: { uid: layer.dataset } };
  const queryKey = ["style-kept", layer.dataset];
  const kept = useQuery({
    queryKey,
    queryFn: () => unwrap(api.GET("/api/maps/styles/{uid}", { params })),
    enabled: may_change,
  });
  const save = useMutation({
    mutationFn: (forget: boolean) =>
      forget
        ? unwrap(api.DELETE("/api/maps/styles/{uid}", { params }))
        : unwrap(api.PUT("/api/maps/styles/{uid}", { params, body: layer })),
    onSuccess: (_, forget) => {
      client.setQueryData(queryKey, !forget);
      client.invalidateQueries({ queryKey: ["changes"] });
    },
  });
  if (!may_change) return null;
  return (
    <>
      <button
        type="button"
        className="plain"
        disabled={save.isPending}
        onClick={() => save.mutate(false)}
      >
        {kept.data ? t.update : t.remember}
      </button>
      {kept.data && (
        <button
          type="button"
          className="plain"
          disabled={save.isPending}
          onClick={() => save.mutate(true)}
        >
          {t.forget}
        </button>
      )}
      {save.isSuccess && <small role="status">{save.variables ? t.forgot : t.saved}</small>}
      {save.error && <p role="alert">{save.error.message}</p>}
    </>
  );
}

export function Personal({
  doc,
  change,
}: {
  doc: MapDocument;
  change: (doc: MapDocument) => void;
}) {
  const { may_change } = useAccess();
  const client = useQueryClient();
  const [name, setName] = useState("");
  const [number, select] = useState(0);
  const list = useQuery({
    queryKey: ["layouts"],
    queryFn: () => unwrap(api.GET("/api/maps/layouts")),
  });
  const own = useMutation({
    mutationFn: async (action: "save" | "remove" | "apply") => {
      const params = { path: { number } };
      if (action === "apply") {
        change(
          (await unwrap(
            api.POST("/api/maps/layouts/{number}", { params, body: { document: doc } }),
          )) as MapDocument,
        );
        return;
      }
      if (action === "remove") {
        await unwrap(api.DELETE("/api/maps/layouts/{number}", { params }));
        select(0);
      } else {
        await unwrap(api.POST("/api/maps/layouts", { body: { name, document: doc } }));
        setName("");
      }
      client.invalidateQueries({ queryKey: ["changes"] });
      await list.refetch();
    },
  });
  return (
    <details>
      <summary>{t.layouts}</summary>
      <fieldset disabled={own.isPending} className="settings-fields">
        <legend>{t.layouts}</legend>
        <p className="quiet">{t.help}</p>
        {may_change && (
          <>
            <label>
              {t.name}
              <input value={name} onChange={(e) => setName(e.target.value)} maxLength={200} />
            </label>
            <button type="button" disabled={!name.trim()} onClick={() => own.mutate("save")}>
              {t.save}
            </button>
          </>
        )}
        {!!list.data?.length && (
          <>
            <label>
              {t.select}
              <select value={number} onChange={(e) => select(Number(e.target.value))}>
                <option value={0}>{t.choose}</option>
                {list.data.map((x) => (
                  <option key={x.id} value={x.id}>
                    {x.name}
                  </option>
                ))}
              </select>
            </label>
            <button type="button" disabled={!number} onClick={() => own.mutate("apply")}>
              {t.apply}
            </button>
            {may_change && (
              <button type="button" disabled={!number} onClick={() => own.mutate("remove")}>
                {t.remove}
              </button>
            )}
          </>
        )}
        {own.error && <p role="alert">{own.error.message}</p>}
        {own.isSuccess && <small role="status">{t.done[own.variables]}</small>}
      </fieldset>
    </details>
  );
}
