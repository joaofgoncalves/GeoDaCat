import { Map as MapIcon, MapPlus } from "lucide-react";
import type { Selection } from "../api/client";
import { en } from "../i18n/en";
import { useAppState } from "../state/state";
import { useAddToMap, useMakeMap } from "./queries";

const t = en.composer;

/** "Make a map" of some datasets, and "Add to the map" when one was open before. */
export function MapButtons({ what }: { what: Selection }) {
  const [{ map, place }, dispatch] = useAppState();
  const make = useMakeMap();
  const add = useAddToMap();
  return (
    <>
      <button
        type="button"
        className="plain"
        title={t.makeMapHint}
        disabled={make.isPending}
        onClick={() => make.mutate({ what, project: place?.project })}
      >
        <MapIcon size={15} /> {t.makeMap}
      </button>
      {map && (
        <button
          type="button"
          className="plain"
          disabled={add.isPending}
          onClick={() =>
            add.mutate(
              { map, what },
              { onSuccess: () => dispatch({ do: "workspace", workspace: "maps", map }) },
            )
          }
        >
          <MapPlus size={15} /> {t.addToMap}
        </button>
      )}
    </>
  );
}
