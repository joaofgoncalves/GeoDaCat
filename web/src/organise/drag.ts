import { type DragEvent, useState } from "react";
import type { Selection } from "../api/client";
import { en } from "../i18n/en";
import { isMarked, type State, selectionOf } from "../state/state";
import type { Drop } from "../ui/TreeRow";

const DATASETS = "application/x-geodacat-datasets";
const PROJECT = "application/x-geodacat-project";

/** Takes the dataset along, or everything that is picked if it is one of those. */
export function dragDatasets(event: DragEvent, state: State, uid: string, total: number) {
  const together = isMarked(state, uid);
  const what: Selection = together ? selectionOf(state) : { uids: [uid] };
  const count = !together ? 1 : state.allMarked ? total : state.marked.size;
  event.dataTransfer.setData(DATASETS, JSON.stringify(what));
  event.dataTransfer.effectAllowed = "copy";
  const label = document.createElement("div");
  label.className = "drag-label";
  label.textContent = en.results.count(count);
  document.body.append(label);
  event.dataTransfer.setDragImage(label, -12, -8);
  setTimeout(() => label.remove());
}

export function dragProject(event: DragEvent, id: number) {
  event.dataTransfer.setData(PROJECT, String(id));
  event.dataTransfer.effectAllowed = "move";
}

/** Lets datasets and projects be dropped on a project. */
export function useDrop(
  onDatasets: (what: Selection) => void,
  onProject: (id: number) => void,
): Drop {
  const [over, setOver] = useState(false);
  return {
    over,
    onDragOver: (event) => {
      if (!event.dataTransfer.types.some((type) => type === DATASETS || type === PROJECT)) return;
      event.preventDefault();
      setOver(true);
    },
    onDragLeave: () => setOver(false),
    onDrop: (event) => {
      event.preventDefault();
      setOver(false);
      const datasets = event.dataTransfer.getData(DATASETS);
      const project = event.dataTransfer.getData(PROJECT);
      if (datasets) onDatasets(JSON.parse(datasets));
      else if (project) onProject(Number(project));
    },
  };
}
