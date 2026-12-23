import { useMutation, useQueryClient } from "@tanstack/react-query";
import { FolderSearch, RotateCcw } from "lucide-react";
import { useState } from "react";
import { api, type CataloguePlace, unwrap } from "../api/client";
import { en } from "../i18n/en";
import { MoveCatalogue } from "../settings/MoveCatalogue";
import { useNewBeginning } from "../settings/place";

const t = en.away;

/** The catalogue was moved to a drive that is not there. It is never replaced without a word. */
export function Away({ place }: { place: CataloguePlace }) {
  const client = useQueryClient();
  const beginAnew = useNewBeginning();
  const [isSearching, setSearching] = useState(false);
  const again = useMutation({
    mutationFn: () => unwrap(api.POST("/api/catalogue/place/try-again")),
    onSettled: () => client.invalidateQueries({ queryKey: ["place"] }),
  });
  const begin = useMutation({
    mutationFn: () => unwrap(api.POST("/api/catalogue/place/usual")),
    onSuccess: beginAnew,
    onSettled: () => client.invalidateQueries(),
  });
  const isBusy = again.isPending || begin.isPending;
  return (
    <div className="rescue">
      <p className="bad" role="alert">
        {place.problem}
      </p>
      <p>{t.text}</p>
      <footer>
        <button type="button" disabled={isBusy} onClick={() => again.mutate()}>
          <RotateCcw size={14} /> {t.again}
        </button>
        <button
          type="button"
          className="plain"
          disabled={isBusy}
          onClick={() => setSearching(true)}
        >
          <FolderSearch size={15} /> {t.search}
        </button>
        <button type="button" className="plain" disabled={isBusy} onClick={() => begin.mutate()}>
          {t.begin}
        </button>
      </footer>
      <p className="quiet">{t.promise(place.usual)}</p>
      {begin.error && (
        <p className="bad" role="alert">
          {begin.error.message}
        </p>
      )}
      {isSearching && <MoveCatalogue onClose={() => setSearching(false)} />}
    </div>
  );
}
