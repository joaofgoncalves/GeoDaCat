import { useQuery } from "@tanstack/react-query";
import { useCallback } from "react";
import { type Access, api, type Item, type Source, unwrap } from "../api/client";
import { useReveal, useSources } from "../api/queries";
import { folderOf } from "../format";
import { joined, useListView } from "../sources/listView";
import { useAppState } from "../state/state";

// Until the server has answered, nothing is offered that it might refuse.
const unknown: Access = {
  is_host: false,
  may_change: false,
  computer: "",
  has_client: false,
  shared: false,
  system: /Windows/.test(navigator.userAgent) ? "windows" : "linux",
};

/** Whether this is the computer GeoDaCat runs on, and what may be done from here. */
export function useAccess(): Access {
  const { data } = useQuery({
    queryKey: ["access"],
    queryFn: () => unwrap(api.GET("/api/access")),
    refetchInterval: 30_000,
  });
  return data ?? unknown;
}

type Paths = Pick<Source, "path" | "network_path">;

/** Where a source is, seen from this computer. */
export function usePathOf(): (source: Paths) => string {
  const { is_host } = useAccess();
  return useCallback(
    (source) => (is_host ? source.path : (source.network_path ?? source.path)),
    [is_host],
  );
}

/** The folder of a dataset as it is shown in lists: by names or as a full path. */
export function useFolderText(): (item: Item) => string {
  const sources = useSources().data;
  const { paths } = useListView();
  const pathOf = usePathOf();
  return useCallback(
    (item) => {
      const source = paths && sources?.find((one) => one.id === item.source_id);
      if (!source) return folderOf(item);
      return joined(pathOf(source), item.path.split("/").slice(0, -1).join("/"));
    },
    [sources, paths, pathOf],
  );
}

const KEY = "geodacat.client";
export const hasClient = () => localStorage.getItem(KEY) === "yes";
export const rememberClient = () => localStorage.setItem(KEY, "yes");

/** Handled by GeoDaCat Client, which asks before it trusts a computer for the first time. */
export function openWithClient(uid: string) {
  window.location.href = `geodacat://open/${window.location.host}/${uid}`;
}

/** Shows a file in Explorer: here, or through the client on another computer. */
export function useOpenFolder(): (assetUid: string) => void {
  const { is_host } = useAccess();
  const reveal = useReveal();
  const [, dispatch] = useAppState();
  return (uid) => {
    if (is_host) reveal.mutate(uid);
    else if (hasClient()) openWithClient(uid);
    else dispatch({ do: "client", uid });
  };
}
