import { type DragEvent, useState } from "react";
import type { Selection } from "../api/client";
import { en } from "../i18n/en";
import { isMarked, type State, selectionOf } from "../state/state";
import type { Drop } from "../ui/TreeRow";

const TYPES = {
  datasets: "application/x-geodacat-datasets",
  maps: "application/x-geodacat-maps",
  project: "application/x-geodacat-project",
} as const;

/** What hangs on the mouse while several things are dragged. */
function showLabel(event: DragEvent, text: string) {
  const label = document.createElement("div");
  label.className = "drag-label";
  label.textContent = text;
  document.body.append(label);
  event.dataTransfer.setDragImage(label, -12, -8);
  setTimeout(() => label.remove());
}

/** Takes the dataset along, or everything that is picked if it is one of those. */
export function dragDatasets(event: DragEvent, state: State, uid: string, total: number) {
  const together = isMarked(state, uid);
  const what: Selection = together ? selectionOf(state) : { uids: [uid] };
  const count = !together ? 1 : state.allMarked ? total : state.marked.size;
  event.dataTransfer.setData(TYPES.datasets, JSON.stringify(what));
  event.dataTransfer.effectAllowed = "copy";
  showLabel(event, en.results.count(count));
}

export function dragMaps(event: DragEvent, uids: string[]) {
  event.dataTransfer.setData(TYPES.maps, JSON.stringify(uids));
  event.dataTransfer.effectAllowed = "move";
  showLabel(event, en.maps.count(uids.length));
}

export function dragProject(event: DragEvent, id: number) {
  event.dataTransfer.setData(TYPES.project, String(id));
  event.dataTransfer.effectAllowed = "move";
}

interface Takes {
  datasets?: (what: Selection) => void;
  maps?: (uids: string[]) => void;
  project?: (id: number) => void;
}

/** Lets things be dropped on a row of a tree: those that it has something to do with. */
export function useDrop(takes: Takes): Drop {
  const [over, setOver] = useState(false);
  const kinds = (Object.keys(TYPES) as (keyof Takes)[]).filter((kind) => takes[kind]);
  return {
    over,
    onDragOver: (event) => {
      if (!kinds.some((kind) => event.dataTransfer.types.includes(TYPES[kind]))) return;
      event.preventDefault();
      setOver(true);
    },
    onDragLeave: () => setOver(false),
    onDrop: (event) => {
      event.preventDefault();
      setOver(false);
      const data = (kind: keyof Takes) => event.dataTransfer.getData(TYPES[kind]);
      if (data("datasets")) takes.datasets?.(JSON.parse(data("datasets")));
      else if (data("maps")) takes.maps?.(JSON.parse(data("maps")));
      else if (data("project")) takes.project?.(Number(data("project")));
    },
  };
}
