import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { api, type Level, unwrap } from "../api/client";
import { en } from "../i18n/en";
import { useAppState } from "../state/state";

interface Wanted {
  kind: "source" | "files";
  folder: string;
  source?: number;
  asset?: string;
}

/** Starts a trial, follows it until it has a result, and ends it when nobody looks any more. */
export function useTrial() {
  const [id, setId] = useState<number | null>(null);
  const start = useMutation({
    mutationFn: (body: Wanted) => unwrap(api.POST("/api/repair/trials", { body })),
    onSuccess: (trial) => setId(trial.id),
  });
  const trial = useQuery({
    queryKey: ["trial", id],
    queryFn: () =>
      unwrap(api.GET("/api/repair/trials/{number}", { params: { path: { number: id ?? 0 } } })),
    enabled: id !== null,
    refetchInterval: (query) => (query.state.data?.state === "looking" ? 300 : false),
    gcTime: 0,
  });
  useEffect(() => {
    if (id === null) return;
    return () => {
      api.DELETE("/api/repair/trials/{number}", { params: { path: { number: id } } });
    };
  }, [id]);
  const data = id === null ? undefined : trial.data;
  return {
    start: (wanted: Wanted) => {
      setId(null);
      start.mutate(wanted);
    },
    forget: () => {
      setId(null);
      start.reset();
    },
    looking:
      start.isPending || (id !== null && !trial.error && (!data || data.state === "looking")),
    problem: start.error?.message ?? trial.error?.message ?? data?.problem ?? null,
    data: data?.state === "done" ? data : undefined,
    seen: data?.seen ?? 0,
  };
}

interface Decision {
  id: number;
  levels?: Level[];
  also?: string[];
  without?: string[];
}

/** After a repair, anything may look different. */
function useRepaired<T>(run: (input: T) => Promise<{ changed: number; undo?: number | null }>) {
  const client = useQueryClient();
  const [, dispatch] = useAppState();
  return useMutation({
    mutationFn: run,
    onSuccess: ({ changed, undo }) =>
      dispatch({ do: "notify", text: en.repair.done(changed), undo, bad: changed === 0 }),
    onError: (error) => dispatch({ do: "notify", text: error.message, bad: true }),
    onSettled: () =>
      client.invalidateQueries({ predicate: ({ queryKey }) => queryKey[0] !== "trial" }),
  });
}

export const useApplyTrial = () =>
  useRepaired(({ id, levels = ["certain", "likely"], also = [], without = [] }: Decision) =>
    unwrap(
      api.POST("/api/repair/trials/{number}/apply", {
        params: { path: { number: id } },
        body: { levels, also, without },
      }),
    ),
  );

export const useRepairOne = () =>
  useRepaired((body: { asset: string; path: string }) =>
    unwrap(api.POST("/api/repair/one", { body })),
  );

/** The spatial files directly in a folder, those that can be the missing one first. */
export const useFilesNear = (asset: string, folder: string) =>
  useQuery({
    queryKey: ["near", asset, folder],
    queryFn: () => unwrap(api.GET("/api/repair/files", { params: { query: { asset, folder } } })),
    enabled: folder !== "",
    retry: false,
  });
