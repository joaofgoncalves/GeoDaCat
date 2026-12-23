import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useMemo, useRef } from "react";
import { api, explain, type Selection, unwrap } from "../api/client";
import type { components } from "../api/schema";
import { en } from "../i18n/en";
import { pauseAfter } from "../online/again";
import { OTHERS } from "../organise/queries";
import { useAppState } from "../state/state";
import { useOnline } from "./Basemap";
import type { MapDocument, MapFrame } from "./document";

type Schemas = components["schemas"];
export type MapEntry = Schemas["MapEntry"];
export type OpenedMap = Omit<Schemas["OpenedMap"], "document"> & { document: MapDocument };
export type PageLayout = Schemas["PageLayout"];
export type FramePicture = Schemas["FramePicture"];
export type ExportState = Schemas["ExportState"];
export type Wishes = NonNullable<Schemas["ExportRequest"]["wishes"]>;

const t = en.composer;

export const useMaps = () =>
  useQuery({
    queryKey: ["maps"],
    queryFn: () => unwrap(api.GET("/api/maps")),
    refetchInterval: OTHERS,
  });

export const openMap = async (uid: string) =>
  (await unwrap(api.GET("/api/maps/{uid}", { params: { path: { uid } } }))) as OpenedMap;

export const useOpenedMap = (uid: string) =>
  useQuery({
    queryKey: ["maps", uid],
    queryFn: () => openMap(uid),
    retry: false,
  });

/** After these, the list and the open map may look different. */
function useChanged() {
  const client = useQueryClient();
  return () => {
    client.invalidateQueries({ queryKey: ["maps"] });
    client.invalidateQueries({ queryKey: ["projects"] }); // they count their maps
  };
}

export function useMakeMap() {
  const changed = useChanged();
  const [, dispatch] = useAppState();
  return useMutation({
    mutationFn: ({ what, project = null }: { what: Selection | null; project?: number | null }) =>
      unwrap(api.POST("/api/maps/from-datasets", { body: { what, project } })),
    onSuccess: (made) => {
      dispatch({ do: "workspace", workspace: "maps", map: made.uid });
      dispatch({ do: "notify", text: en.maps.made(made.name), undo: made.undo, minor: true });
    },
    onError: (error) => dispatch({ do: "notify", text: error.message, bad: true }),
    onSettled: changed,
  });
}

export function useAddToMap() {
  const changed = useChanged();
  const [, dispatch] = useAppState();
  return useMutation({
    mutationFn: ({ map, what }: { map: string; what: Selection }) =>
      unwrap(
        api.POST("/api/maps/{uid}/layers", { params: { path: { uid: map } }, body: { what } }),
      ),
    onSuccess: () => dispatch({ do: "notify", text: t.added }),
    onError: (error) => dispatch({ do: "notify", text: error.message, bad: true }),
    onSettled: changed,
  });
}

/** Keeps a picture with a map, for a logo or a legend. */
export async function uploadPicture(map: string, picture: Blob): Promise<number> {
  if (picture.size > 5_000_000) throw new Error(en.composer.tooLarge);
  const response = await fetch(`/api/maps/${map}/pictures`, {
    method: "POST",
    body: picture,
    headers: { "Content-Type": "application/octet-stream" },
  });
  const body = await response.json();
  if (!response.ok) throw new Error(explain(body));
  return body.picture;
}

export function useMapChange() {
  const changed = useChanged();
  const [, dispatch] = useAppState();
  return useMutation({
    mutationFn: async (
      change: { uid: string } & ({ rename: string } | { copy: true } | { remove: true }),
    ) => {
      const path = { params: { path: { uid: change.uid } } };
      if ("rename" in change)
        return unwrap(api.PATCH("/api/maps/{uid}", { ...path, body: { name: change.rename } }));
      if ("copy" in change) return unwrap(api.POST("/api/maps/{uid}/copy", path));
      return unwrap(api.DELETE("/api/maps/{uid}", path));
    },
    onSuccess: (done, change) => {
      if ("remove" in change && done.undo) {
        dispatch({ do: "notify", text: t.removed, undo: done.undo });
      }
    },
    onError: (error) => dispatch({ do: "notify", text: error.message, bad: true }),
    onSettled: changed,
  });
}

const FAREWELL = 50_000; // bytes; browsers send at most 64 kB for a page that is being closed

/** Whether the browser finishes sending this map when its window is closed meanwhile. */
export const isLight = (document: MapDocument) =>
  new TextEncoder().encode(JSON.stringify(document)).length < FAREWELL;

export const saveMap = (uid: string, revision: number, document: MapDocument) =>
  unwrap(
    api.PUT("/api/maps/{uid}", {
      params: { path: { uid } },
      body: { revision, document },
      keepalive: isLight(document),
    }),
  );

/** The answer to a question that a newer one has overtaken. */
class Overtaken extends Error {}

/** Where everything lies on the page, with a drawing of each element. */
export function usePageLayout(document: MapDocument, name = "") {
  const body = useMemo(() => ({ document, name }), [document, name]);
  return useQuery({
    queryKey: ["map-page", body],
    queryFn: () => unwrap(api.POST("/api/maps/draw/page", { body })),
    placeholderData: keepPreviousData,
    retry: false,
  });
}

/** One map of the page as a picture. Only what changes its drawing asks for a new one. */
export function useFramePicture(
  uid: string,
  document: MapDocument,
  frame: MapFrame,
  pixels: number,
) {
  const online = useOnline();
  const number = useRef(0);
  const channel = useRef(Math.random().toString(36).slice(2, 12));
  const key = useMemo(
    () =>
      JSON.stringify([
        document.font,
        document.layers,
        frame,
        document.frames.filter(
          (f) => f.id === frame.parent || f.parent === frame.id || f.id === frame.linked_to,
        ),
        pixels,
      ]),
    [document.font, document.layers, document.frames, frame, pixels],
  );
  const wanted = useRef(key);
  wanted.current = key;
  return useQuery({
    queryKey: ["map-frame", uid, frame.id, key, online],
    queryFn: async (): Promise<FramePicture> => {
      number.current += 1;
      const picture = await unwrap(
        api.POST("/api/maps/draw/frame", {
          body: {
            document,
            online,
            frame: frame.id,
            pixels: Math.round(pixels),
            channel: `${uid}:${frame.id}:${channel.current}`,
            number: number.current,
          },
        }),
      );
      if (!picture.image) throw new Overtaken(t.drawing); // nothing to keep
      return picture as FramePicture;
    },
    enabled: pixels >= 16,
    placeholderData: keepPreviousData,
    staleTime: Number.POSITIVE_INFINITY,
    // A web service that failed, or a drive that was away, may be back. Nothing else would ask.
    refetchInterval: ({ state }) =>
      state.data?.problems.some((one) => one.passing) && pauseAfter(state.dataUpdateCount - 1),
    // Wanted again already, as after a change and its undoing.
    retry: (count, error) => error instanceof Overtaken && wanted.current === key && count < 5,
    retryDelay: 50,
  });
}

/** Draws the maps of a page once more, for somebody who does not want to wait for a service. */
export function useDrawAgain(uid: string) {
  const client = useQueryClient();
  return () => client.refetchQueries({ queryKey: ["map-frame", uid], type: "active" });
}

export function useFit() {
  return useMutation({
    mutationFn: (body: { document: MapDocument; frame: string; layers?: string[] | null }) =>
      unwrap(api.POST("/api/maps/fit", { body })),
  });
}

export function useStartExport() {
  return useMutation({
    mutationFn: (body: { map: string; wishes: Wishes }) =>
      unwrap(api.POST("/api/maps/export", { body })),
  });
}

export const useExport = (uid: string | null) =>
  useQuery({
    queryKey: ["map-export", uid],
    queryFn: () =>
      unwrap(api.GET("/api/maps/exports/{uid}", { params: { path: { uid: uid ?? "" } } })),
    enabled: uid !== null,
    refetchInterval: (query) => (query.state.data?.state === "running" ? 500 : false),
  });

export const cancelExport = (uid: string) =>
  unwrap(api.DELETE("/api/maps/exports/{uid}", { params: { path: { uid } } }));
