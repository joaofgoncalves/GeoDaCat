import { useQuery } from "@tanstack/react-query";
import { api, type ImageView, unwrap } from "../api/client";
import type { Style } from "./image";

export const useView = (uid: string | undefined) =>
  useQuery({
    queryKey: ["view", uid],
    queryFn: () =>
      unwrap(
        api.GET("/api/datasets/{uid}/view", { params: { path: { uid: uid ?? "" } } }),
      ) as Promise<ImageView>,
    enabled: uid !== undefined,
    staleTime: 60_000,
    retry: false,
  });

type Wanted = Pick<Style, "bands" | "index" | "mode">;

export const useStatistics = (uid: string | undefined, style: Wanted | null) =>
  useQuery({
    queryKey: ["statistics", uid, style?.bands, style?.index, style?.mode],
    queryFn: () =>
      unwrap(
        api.GET("/api/datasets/{uid}/statistics", {
          params: {
            path: { uid: uid ?? "" },
            query: {
              bands: (style?.bands ?? []).join(","),
              index: style?.index ?? false,
              mode: style?.mode ?? "plain",
            },
          },
        }),
      ),
    enabled: uid !== undefined && style !== null,
    staleTime: 60_000,
    retry: false,
  });

/** What the raster holds at the place that was clicked. */
export const useValues = (uid: string, at: { lon: number; lat: number } | null) =>
  useQuery({
    queryKey: ["values", uid, at],
    queryFn: () =>
      unwrap(
        api.GET("/api/datasets/{uid}/values", {
          params: { path: { uid }, query: { lon: at?.lon ?? 0, lat: at?.lat ?? 0 } },
        }),
      ),
    enabled: at !== null,
    staleTime: 60_000,
    retry: false,
  });
