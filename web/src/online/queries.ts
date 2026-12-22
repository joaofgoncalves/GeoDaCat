import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, type NewService, type Question, type ServiceChange, unwrap } from "../api/client";

/** The addresses of all backgrounds. They change only with a new version of GeoDaCat. */
export function useBasemaps() {
  return useQuery({
    queryKey: ["basemaps"],
    queryFn: () => unwrap(api.GET("/api/basemaps")),
    staleTime: Number.POSITIVE_INFINITY,
  }).data;
}

export const useExamples = () =>
  useQuery({
    queryKey: ["online", "examples"],
    queryFn: () => unwrap(api.GET("/api/online/examples")),
    staleTime: Number.POSITIVE_INFINITY,
  }).data;

export const useServiceLayers = (id: number, enabled = true) =>
  useQuery({
    queryKey: ["folders", "service", id], // looked at again after a scan, like folders
    queryFn: () =>
      unwrap(
        api.GET("/api/online/services/{source_id}/layers", { params: { path: { source_id: id } } }),
      ),
    enabled,
  });

const one = (id: number) => ({ params: { path: { source_id: id } } });

export const useService = (id: number) =>
  useQuery({
    queryKey: ["online", "service", id],
    queryFn: () => unwrap(api.GET("/api/online/services/{source_id}", one(id))),
    staleTime: 0,
    gcTime: 0,
  });

/** Everything the service has. It may have to be asked first, which takes a moment. */
export const useOffer = (id: number, enabled: boolean) =>
  useQuery({
    queryKey: ["online", "offer", id],
    queryFn: () => unwrap(api.GET("/api/online/services/{source_id}/offer", one(id))),
    enabled,
    retry: false,
  });

export const useTouched = (id: number) =>
  useQuery({
    queryKey: ["online", "touched", id],
    queryFn: () => unwrap(api.GET("/api/online/services/{source_id}/touched", one(id))),
    staleTime: 0,
    gcTime: 0,
  }).data;

export const useFindServices = () =>
  useMutation({
    mutationFn: (question: Question) => unwrap(api.POST("/api/online/find", { body: question })),
  });

function useServiceMutation<T, R>(run: (input: T) => Promise<R>) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: run,
    onSuccess: () => {
      for (const key of ["sources", "search", "map", "folders", "dataset"]) {
        client.invalidateQueries({ queryKey: [key] });
      }
    },
  });
}

export const useAddService = () =>
  useServiceMutation((service: NewService) =>
    unwrap(api.POST("/api/online/services", { body: service })),
  );

export const useChangeService = () =>
  useServiceMutation(({ id, ...change }: ServiceChange & { id: number }) =>
    unwrap(api.PATCH("/api/online/services/{source_id}", { ...one(id), body: change })),
  );
