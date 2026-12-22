import { useMutation, useQueries, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  api,
  type FoundService,
  type ListedService,
  type NewService,
  type Question,
  type ServiceChange,
  unwrap,
} from "../api/client";

type ListedWay = ListedService["ways"][number];

/** The addresses of all backgrounds. They change only with a new version of GeoDaCat. */
export function useBasemaps() {
  return useQuery({
    queryKey: ["basemaps"],
    queryFn: () => unwrap(api.GET("/api/basemaps")),
    staleTime: Number.POSITIVE_INFINITY,
  }).data;
}

/** Services of institutions, to choose from. No service is asked for this. */
export const useDirectory = () =>
  useQuery({
    queryKey: ["online", "directory"],
    queryFn: () => unwrap(api.GET("/api/online/directory")),
  }).data;

const PATIENTS = 4; // services asked side by side
const FRESH = 10 * 60_000;

const asked = ({ kind, address }: ListedWay) => ["online", "asked", kind, address];

/** What each of the services offers. A few are asked at a time, and answers are kept, so that one
 * can go back and choose more. */
export function useAsked(ways: ListedWay[]) {
  const client = useQueryClient();
  let running = 0;
  return useQueries({
    queries: ways.map((way) => {
      const state = client.getQueryState(asked(way));
      const isDone = state !== undefined && state.status !== "pending";
      return {
        queryKey: asked(way),
        queryFn: async () => {
          const { kind, address } = way;
          const body = { kind, address, user: "", password: "" };
          const [service] = await unwrap(api.POST("/api/online/find", { body }));
          return service as FoundService;
        },
        enabled: isDone || running++ < PATIENTS,
        retry: false,
        staleTime: FRESH,
        gcTime: FRESH,
      };
    }),
  });
}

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
      client.invalidateQueries({ queryKey: ["online", "directory"] }); // it says what is added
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
