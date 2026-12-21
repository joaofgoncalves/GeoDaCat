import { useAppState } from "../state/state";
import { MapEditor } from "./MapEditor";
import { MapList } from "./MapList";

/** The workspace for maps: the list of them, or the one that is open. */
export default function Composer() {
  const [{ map }] = useAppState();
  return map ? <MapEditor key={map} uid={map} /> : <MapList />;
}
