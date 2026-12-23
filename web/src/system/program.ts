import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useSyncExternalStore } from "react";
import { api, unwrap } from "../api/client";
import { en } from "../i18n/en";
import { useAccess } from "../network/access";
import { useAppState } from "../state/state";

/** How the program runs on this computer. Only its user may know and change it. */
export function useProgram() {
  const { is_host } = useAccess();
  return useQuery({
    queryKey: ["program"],
    queryFn: () => unwrap(api.GET("/api/program")),
    enabled: is_host,
    staleTime: 60_000,
  });
}

export function useChangeProgram() {
  const client = useQueryClient();
  const [, dispatch] = useAppState();
  return useMutation({
    mutationFn: (body: { starts_at_sign_in: boolean }) =>
      unwrap(api.PATCH("/api/program", { body })),
    onSuccess: (now) => client.setQueryData(["program"], now),
    onError: (error) => dispatch({ do: "notify", text: error.message, bad: true }),
  });
}

/** Where a password goes, to be said before somebody types one. */
export function useKeeperText(): string {
  const keeper = useProgram().data?.keeper;
  return en.keepers[keeper ?? "unknown"];
}

let gone = false;
const waiting = new Set<() => void>();
const listen = (changed: () => void) => {
  waiting.add(changed);
  return () => waiting.delete(changed);
};

/** Whether the user has quit GeoDaCat in this page. */
export const useHasQuit = () => useSyncExternalStore(listen, () => gone);

export function useQuit() {
  const [, dispatch] = useAppState();
  return useMutation({
    mutationFn: () => unwrap(api.POST("/api/program/quit")),
    onSuccess: () => {
      gone = true;
      for (const changed of waiting) changed();
    },
    onError: (error) => dispatch({ do: "notify", text: error.message, bad: true }),
  });
}
