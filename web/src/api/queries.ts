import {
  keepPreviousData,
  type UseQueryOptions,
  useMutation,
  useQueries,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query";
import { useEffect, useRef } from "react";
import { queryOf, sortOf, useAppState } from "../state/state";
import {
  api,
  type Dismissal,
  type NewSource,
  type Query,
  type SortKey,
  type Source,
  type SourceChange,
  unwrap,
} from "./client";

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
    ?.map((s) =>
      [
        s.id,
        s.datasets,
        s.to_read,
        s.to_draw,
        s.missing,
        s.held,
        s.online,
        s.last_scan?.finished_at,
      ].join(),
    )
    .join(";");
  const last = useRef({ mark, at: 0 });
  useEffect(() => {
    if (mark === undefined || mark === last.current.mark) return;
    const wait = Math.max(0, last.current.at + 1500 - Date.now());
    const timer = setTimeout(() => {
      last.current = { mark, at: Date.now() };
      for (const key of ["search", "map", "dataset", "folders", "problems", "rows"]) {
        client.invalidateQueries({ queryKey: [key] });
      }
    }, wait);
    return () => clearTimeout(timer);
  }, [mark, client]);
}

/** The totals, the counts of the filters, and the rows between two positions that have arrived. */
export function useResults(first: number, last: number) {
  const [state] = useAppState();
  const query = queryOf(state);
  const order = { sort: sortOf(state), descending: state.descending };
  const options = (page: number) => ({
    queryKey: ["search", query, order, page],
    queryFn: () =>
      unwrap(
        api.POST("/api/search", {
          body: { query, ...order, offset: page * PAGE, limit: PAGE, facets: page === 0 },
        }),
      ),
  });
  const { head, rows, error } = usePages(options, first, last, (answer) => answer.items);
  return {
    total: head.data?.total ?? 0,
    hidden: head.data?.hidden ?? 0,
    facets: head.data?.facets ?? null,
    row: (index: number) => rows.get(index),
    loaded: head.data !== undefined,
    error,
  };
}

/** Days of a month, as `2005-03`, that have data, whichever dates are chosen. */
export function useDaysWithData(query: Query, month: string) {
  const {
    day_from: _,
    day_to: __,
    year_from: ___,
    year_to: ____,
    ...choices
  } = query.choices ?? {};
  const asked = { ...query, choices };
  return useQuery({
    queryKey: ["search", "days", asked, month],
    queryFn: async () =>
      new Set(await unwrap(api.POST("/api/search/days", { body: { query: asked, month } }))),
  }).data;
}

/** Datasets that another question finds than the one on screen. At most 100. */
export function useResultsIn(query: Query, sort: SortKey) {
  return useQuery({
    queryKey: ["search", query, sort],
    queryFn: () => unwrap(api.POST("/api/search", { body: { query, sort, limit: PAGE } })),
  });
}

interface PageOptions<T> {
  queryKey: readonly unknown[];
  queryFn: () => Promise<T>;
  retry?: boolean;
}

/** The first page, which also has the totals, and the pages between two positions. */
function usePages<T, R>(
  options: (page: number) => PageOptions<T>,
  first: number,
  last: number,
  rowsOf: (answer: T) => R[],
) {
  // On its own, because only a single query can keep its old answer until the new one arrives.
  const head = useQuery<T>({
    ...options(0),
    placeholderData: keepPreviousData as (before: T | undefined) => T | undefined,
  } as UseQueryOptions<T>);
  const pages: number[] = [];
  for (let page = Math.floor(first / PAGE); page <= Math.floor(last / PAGE); page++) {
    if (page > 0) pages.push(page);
  }
  const answers = useQueries({ queries: pages.map(options) });
  const rows = new Map<number, R>();
  const keep = (page: number, answer: T | undefined) => {
    if (!answer) return;
    for (const [i, row] of rowsOf(answer).entries()) rows.set(page * PAGE + i, row);
  };
  keep(0, head.data);
  answers.forEach((answer, i) => {
    keep(pages[i] ?? 0, answer.data as T | undefined);
  });
  return { head, rows, error: head.error ?? answers.find((answer) => answer.error)?.error ?? null };
}

export interface RowOrder {
  sort: number | null;
  descending: boolean;
  text: string;
}

/** The attribute table of a dataset, as far as the rows between two positions have arrived. */
export function useRows(uid: string, order: RowOrder, first: number, last: number) {
  const options = (page: number) => ({
    queryKey: ["rows", uid, order, page],
    queryFn: () =>
      unwrap(
        api.GET("/api/datasets/{uid}/rows", {
          params: {
            path: { uid },
            query: {
              sort: order.sort ?? undefined,
              descending: order.descending,
              text: order.text.trim() || undefined,
              offset: page * PAGE,
              limit: PAGE,
            },
          },
        }),
      ),
    retry: false,
  });
  const { head, rows, error } = usePages(options, first, last, (answer) => answer.rows);
  return {
    head: head.data,
    // Sorting and searching a large table can take seconds, with the old rows still in view.
    waiting: head.isPlaceholderData || head.isPending,
    row: (index: number) => rows.get(index),
    error,
  };
}

export function useColumnSummary(uid: string, column: number, enabled: boolean) {
  return useQuery({
    queryKey: ["rows", uid, "column", column],
    queryFn: () =>
      unwrap(
        api.GET("/api/datasets/{uid}/columns/{column}", { params: { path: { uid, column } } }),
      ),
    enabled,
    retry: false,
  });
}

/** The shape of the chosen row, to show it on the map. */
export function useRowShape() {
  const [{ table }] = useAppState();
  const uid = table?.uid ?? "";
  const fid = table?.row ?? 0;
  const enabled = table !== null && table.row !== null;
  const answer = useQuery({
    queryKey: ["rows", uid, "shape", fid],
    queryFn: () =>
      unwrap(api.GET("/api/datasets/{uid}/rows/{fid}/shape", { params: { path: { uid, fid } } })),
    enabled,
    retry: false,
  });
  return enabled ? ((answer.data?.shape as GeoJSON.Geometry | null | undefined) ?? null) : null;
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

/** What to draw in a part of the world, and the box around all results. */
export function useMap(
  view: [number, number, number, number] | null,
  width: number,
  enabled: boolean,
) {
  const [state] = useAppState();
  const query = queryOf(state);
  return useQuery({
    queryKey: ["map", query, view, width],
    queryFn: () => unwrap(api.POST("/api/search/map", { body: { query, view, width } })),
    enabled,
    placeholderData: keepPreviousData,
  });
}

export function usePlaces(text: string) {
  return useQuery({
    queryKey: ["places", text],
    queryFn: () => unwrap(api.GET("/api/places", { params: { query: { text } } })),
    enabled: text.trim().length >= 2,
    staleTime: Number.POSITIVE_INFINITY,
    placeholderData: keepPreviousData,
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

/** The computers that Windows finds on the network now. It takes a moment, so it is asked once. */
export function useComputers(enabled: boolean) {
  return useQuery({
    queryKey: ["computers"],
    queryFn: () => unwrap(api.GET("/api/computers")),
    enabled,
    staleTime: 300_000,
    retry: false,
  });
}

/** Opens a computer of the network in Explorer, where Windows asks for the password. */
export const useOpenInExplorer = () =>
  useChange((path: string) => unwrap(api.POST("/api/browse/explorer", { body: { path } })));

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
    mutationFn: (body: NewSource) => unwrap(api.POST("/api/sources", { body })),
    onSuccess: () => client.invalidateQueries({ queryKey: ["sources"] }),
  });
};

export const useAddExample = () => {
  const client = useQueryClient();
  return useMutation({
    mutationFn: () => unwrap(api.POST("/api/sources/example")),
    onSuccess: () => client.invalidateQueries({ queryKey: ["sources"] }),
  });
};

export const useChangeSource = () =>
  useChange(({ id, ...body }: { id: number } & SourceChange) =>
    unwrap(api.PATCH("/api/sources/{source_id}", { params: { path: { source_id: id } }, body })),
  );

export const useScanSource = () =>
  useChange(({ id, accept = false }: { id: number; accept?: boolean }) =>
    unwrap(
      api.POST("/api/sources/{source_id}/scan", {
        params: { path: { source_id: id }, query: { accept_missing: accept } },
      }),
    ),
  );

/** Removes the entries of files that are gone. */
export const useForgetMissing = () =>
  useChange((id: number) =>
    unwrap(api.DELETE("/api/sources/{source_id}/missing", { params: { path: { source_id: id } } })),
  );

/** Tries the files again that could not be read. */
export const useRetry = () =>
  useChange((id: number) =>
    unwrap(api.POST("/api/sources/{source_id}/retry", { params: { path: { source_id: id } } })),
  );

/** Stops warning about files or folders, or starts again. */
export const useDismiss = () => {
  const client = useQueryClient();
  return useChange(async (body: Dismissal) => {
    await unwrap(api.POST("/api/problems/dismiss", { body }));
    await client.invalidateQueries({ queryKey: ["problems"] });
  });
};

/** Opens a source, or a folder in it, in Explorer. Only on the computer GeoDaCat runs on. */
export const useRevealSource = () =>
  useChange(({ id, folder }: { id: number; folder?: number }) =>
    unwrap(
      api.POST("/api/sources/{source_id}/reveal", {
        params: { path: { source_id: id }, query: { folder } },
      }),
    ),
  );

export const useNetwork = () =>
  useQuery({
    queryKey: ["network"],
    queryFn: () => unwrap(api.GET("/api/network")),
    refetchInterval: 5000,
  });

/** Windows takes a second or two to answer this, so it is asked only where it matters. */
export const useSurroundings = (enabled: boolean) =>
  useQuery({
    queryKey: ["surroundings"],
    queryFn: () => unwrap(api.GET("/api/network/surroundings")),
    enabled,
    refetchInterval: 15_000,
  });

export const useChangeNetwork = () => {
  const client = useQueryClient();
  const [, dispatch] = useAppState();
  return useMutation({
    mutationFn: (body: { on?: boolean; changes_from_host_only?: boolean }) =>
      unwrap(api.PATCH("/api/network", { body })),
    onSuccess: (state) => client.setQueryData(["network"], state),
    onSettled: () => {
      for (const key of ["network", "access"]) client.invalidateQueries({ queryKey: [key] });
    },
    onError: (error) => dispatch({ do: "notify", text: error.message, bad: true }),
  });
};

export function useScans(source: number) {
  return useQuery({
    queryKey: ["scans", source],
    queryFn: () =>
      unwrap(
        api.GET("/api/sources/{source_id}/scans", { params: { path: { source_id: source } } }),
      ),
    refetchInterval: 3000,
  });
}

export const useRemoveSource = () =>
  useChange((id: number) =>
    unwrap(api.DELETE("/api/sources/{source_id}", { params: { path: { source_id: id } } })),
  );

export const useReveal = () =>
  useChange((uid: string) =>
    unwrap(api.POST("/api/assets/{uid}/reveal", { params: { path: { uid } } })),
  );
