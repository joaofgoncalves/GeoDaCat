import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useCallback, useEffect, useRef } from "react";
import { api, type CataloguePlace, unwrap } from "../api/client";
import { en } from "../i18n/en";
import { chosenBackground, isBasemap } from "../map/basemap";
import { useAccess } from "../network/access";
import { ownBackgrounds, shownLayers } from "../online/shown";
import { useAppState } from "../state/state";

const t = en.catalogue;

export const isMoving = (place: CataloguePlace | undefined) =>
  place?.move != null && !place.move.is_over;

/** Where the catalogue lies. Asked often only while something can happen to it by itself. */
export function useCataloguePlace() {
  const { is_host } = useAccess();
  return useQuery({
    queryKey: ["place"],
    queryFn: () => unwrap(api.GET("/api/catalogue/place")),
    enabled: is_host,
    refetchInterval: ({ state: { data } }) => {
      if (isMoving(data)) return 500;
      if (data?.is_away) return 2_000;
      return data && !data.is_usual ? 10_000 : false; // on a drive that may be unplugged
    },
  });
}

/** For another catalogue: nothing of the last one may stay on the page. */
export function useNewBeginning() {
  const client = useQueryClient();
  const [, dispatch] = useAppState();
  return useCallback(() => {
    for (const what of ["clear", "unmark", "closeTable"] as const) dispatch({ do: what });
    dispatch({ do: "select", uid: null });
    dispatch({ do: "workspace", workspace: "data" });
    // What this browser remembers of layers that are gone.
    shownLayers.set([]);
    ownBackgrounds.set([]);
    if (!isBasemap(chosenBackground.get())) chosenBackground.set("quiet");
    client.removeQueries({ type: "inactive" });
  }, [client, dispatch]);
}

/** Says how a move has ended, also when the settings are closed, and loads the page anew when the
 * catalogue has gone or is back. */
export function usePlaceNews(): CataloguePlace | undefined {
  const client = useQueryClient();
  const [, dispatch] = useAppState();
  const beginAnew = useNewBeginning();
  const place = useCataloguePlace().data;
  const before = useRef<CataloguePlace | undefined>(undefined);
  useEffect(() => {
    const last = before.current;
    before.current = place;
    if (!place || !last) return;
    const { move } = place;
    // A quick move is over before the page has asked for the first time.
    const hasEnded = move?.is_over && (isMoving(last) || last.move?.uid !== move.uid);
    if (hasEnded) {
      if (move.how === "use" && !move.problem) beginAnew();
      dispatch({
        do: "notify",
        text: move.problem ?? t.done(place.folder ?? ""),
        bad: move.problem !== null,
      });
    }
    if (hasEnded || last.is_away !== place.is_away) client.invalidateQueries();
  }, [place, client, dispatch, beginAnew]);
  return place;
}

/** Starts it. The page about the catalogue shows how far it is. */
export function useMoveCatalogue() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ folder, how }: { folder: string; how: "move" | "use" }) =>
      unwrap(api.POST("/api/catalogue/place/move", { body: { folder, how, sure: true } })),
    onSuccess: () => client.invalidateQueries({ queryKey: ["place"], exact: true }),
  });
}
