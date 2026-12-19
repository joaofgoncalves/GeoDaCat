import {
  keepPreviousData,
  useMutation,
  useQueries,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query";
import { useEffect, useRef } from "react";
import { type State, useAppState } from "../state/state";
import { api, type Item, type Source, type SourceOptions, unwrap } from "./client";

export const PAGE = 100;
const BUSY = 1000;
const QUIET = 10_000;

export const isBusy = (source: Source) => !["idle", "paused"].includes(source.activity);

export function useSources() {
  return useQuery({
    queryKey: ["sources"],
    queryFn: () => unwrap(api.GET("/api/sources")),
    refetchInterval: (query) => (query.state.data?.some(isBusy) ? BUSY : QUIET),
  });
}

/** Refreshes results while a scan adds to them, but not more often than people can follow. */
export function useFreshResults() {
  const client = useQueryClient();
  const sources = useSources().data;
  const mark = sources
    ?.map((s) => [s.id, s.datasets, s.to_read, s.to_draw, s.missing, s.online].join())
    .join(";");
  const last = useRef({ mark, at: 0 });
  useEffect(() => {
    if (mark === undefined || mark === last.current.mark) return;
    const wait = Math.max(0, last.current.at + 1500 - Date.now());
    const timer = setTimeout(() => {
      last.current = { mark, at: Date.now() };
      for (const key of ["datasets", "dataset", "folders", "footprints", "problems"]) {
        client.invalidateQueries({ queryKey: [key] });
      }
    }, wait);
    return () => clearTimeout(timer);
  }, [mark, client]);
}

function filters(state: State) {
  return {
    source: state.place?.folder ? undefined : state.place?.source,
    folder: state.place?.folder ?? undefined,
    kind: state.kinds.length ? state.kinds : undefined,
    text: state.text.trim() || undefined,
  };
}

/** The totals, and the rows between two positions as far as they have arrived. */
export function useResults(first: number, last: number) {
  const [state] = useAppState();
  const wanted = { ...filters(state), sort: state.sort, descending: state.descending };
  const pages: number[] = [0];
  for (let page = Math.floor(first / PAGE); page <= Math.floor(last / PAGE); page++) {
    if (page > 0) pages.push(page);
  }
  const answers = useQueries({
    queries: pages.map((page) => ({
      queryKey: ["datasets", wanted, page],
      queryFn: () =>
        unwrap(
          api.GET("/api/datasets", {
            params: { query: { ...wanted, offset: page * PAGE, limit: PAGE } },
          }),
        ),
      placeholderData: page === 0 ? keepPreviousData : undefined,
    })),
  });
  const rows = new Map<number, Item>();
  answers.forEach((answer, i) => {
    answer.data?.items.forEach((item, j) => {
      rows.set((pages[i] ?? 0) * PAGE + j, item);
    });
  });
  const head = answers[0];
  return {
    total: head?.data?.total ?? 0,
    kinds: head?.data?.kinds ?? {},
    row: (index: number) => rows.get(index),
    loaded: head?.data !== undefined,
    error: answers.find((answer) => answer.error)?.error ?? null,
  };
}

export function useDataset(uid: string | null) {
  return useQuery({
    queryKey: ["dataset", uid],
    queryFn: () =>
      unwrap(api.GET("/api/datasets/{uid}", { params: { path: { uid: uid as string } } })),
    enabled: uid !== null,
    placeholderData: keepPreviousData,
  });
}

export function useFolders(source: number, parent: number | null, enabled = true) {
  return useQuery({
    queryKey: ["folders", source, parent],
    queryFn: () =>
      unwrap(
        api.GET("/api/sources/{source_id}/folders", {
          params: { path: { source_id: source }, query: { parent: parent ?? undefined } },
        }),
      ),
    enabled,
  });
}

export function useFootprints(view: string | null, enabled = true) {
  const [state] = useAppState();
  const wanted = filters(state);
  return useQuery({
    queryKey: ["footprints", wanted, view],
    queryFn: () =>
      unwrap(
        api.GET("/api/footprints", { params: { query: { ...wanted, view: view ?? undefined } } }),
      ),
    enabled,
    placeholderData: view ? keepPreviousData : undefined,
  });
}

export function useProblems(source: number | null, enabled: boolean) {
  return useQuery({
    queryKey: ["problems", source],
    queryFn: () =>
      unwrap(api.GET("/api/problems", { params: { query: { source: source ?? undefined } } })),
    enabled,
  });
}

export function useBrowse(path: string, enabled: boolean) {
  return useQuery({
    queryKey: ["browse", path],
    queryFn: () => unwrap(api.GET("/api/browse", { params: { query: { path } } })),
    enabled,
    retry: false,
    placeholderData: keepPreviousData,
  });
}

/** Runs a change, shows its error, and brings the list of sources up to date. */
function useChange<T, R>(change: (input: T) => Promise<R>) {
  const client = useQueryClient();
  const [, dispatch] = useAppState();
  return useMutation({
    mutationFn: change,
    onSettled: () => client.invalidateQueries({ queryKey: ["sources"] }),
    onError: (error) => dispatch({ do: "notify", text: error.message, bad: true }),
  });
}

export const useAddSource = () => {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (body: { path: string } & SourceOptions) =>
      unwrap(api.POST("/api/sources", { body })),
    onSuccess: () => client.invalidateQueries({ queryKey: ["sources"] }),
  });
};

export const useChangeSource = () =>
  useChange(
    ({ id, ...body }: { id: number; name?: string; paused?: boolean; options?: SourceOptions }) =>
      unwrap(api.PATCH("/api/sources/{source_id}", { params: { path: { source_id: id } }, body })),
  );

export const useScanSource = () =>
  useChange((id: number) =>
    unwrap(api.POST("/api/sources/{source_id}/scan", { params: { path: { source_id: id } } })),
  );

export const useRemoveSource = () =>
  useChange((id: number) =>
    unwrap(api.DELETE("/api/sources/{source_id}", { params: { path: { source_id: id } } })),
  );

export const useReveal = () =>
  useChange((uid: string) =>
    unwrap(api.POST("/api/assets/{uid}/reveal", { params: { path: { uid } } })),
  );
