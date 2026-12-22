import { type FormEvent, useId, useState } from "react";
import type { Project } from "../api/client";
import { en } from "../i18n/en";
import { useAppState } from "../state/state";
import { Dialog } from "../ui/Dialog";
import { flat, possibleParents, treeOf } from "./projectTree";
import {
  useAddProject,
  useChangeProject,
  useProjectFromFolders,
  useProjects,
  useRemoveProject,
} from "./queries";

const t = en.projects;

interface Props {
  /** The project to change; without one, a new one is made. */
  project?: Project;
  parent?: number | null;
  onMade?: (id: number, name: string) => void;
  onClose: () => void;
}

export function ProjectDialog({ project, parent = null, onMade, onClose }: Props) {
  const id = useId();
  const [name, setName] = useState(project?.name ?? "");
  const [description, setDescription] = useState(project?.description ?? "");
  const [inside, setInside] = useState(project ? project.parent_id : parent);
  const add = useAddProject();
  const change = useChangeProject();
  const tree = treeOf(useProjects().data ?? []);
  const parents = possibleParents(tree, project?.id ?? null);
  const submit = (event: FormEvent) => {
    event.preventDefault();
    const body = { name: name.trim(), description, parent_id: inside };
    if (project) change.mutate({ id: project.id, ...body }, { onSuccess: onClose });
    else
      add.mutate(body, {
        onSuccess: (made) => {
          onMade?.(made.id, body.name);
          onClose();
        },
      });
  };
  return (
    <Dialog title={project ? t.edit(project.name) : t.new} open onClose={onClose}>
      <form onSubmit={submit}>
        <div className="field">
          <label htmlFor={`${id}-name`}>{t.name}</label>
          <input
            id={`${id}-name`}
            value={name}
            autoFocus
            onChange={(event) => setName(event.target.value)}
          />
        </div>
        {parents.length > 0 && (
          <div className="field">
            <label htmlFor={`${id}-inside`}>{t.inside}</label>
            <select
              id={`${id}-inside`}
              value={inside ?? ""}
              onChange={(event) => setInside(Number(event.target.value) || null)}
            >
              <option value="">{t.top}</option>
              {parents.map((branch) => (
                <option key={branch.project.id} value={branch.project.id}>
                  {branch.trail.join(" / ")}
                </option>
              ))}
            </select>
          </div>
        )}
        <div className="field">
          <label htmlFor={`${id}-description`}>{t.description}</label>
          <textarea
            id={`${id}-description`}
            rows={3}
            value={description}
            onChange={(event) => setDescription(event.target.value)}
          />
        </div>
        <footer>
          <button type="button" className="plain" onClick={onClose}>
            {en.cancel}
          </button>
          <button type="submit" disabled={!name.trim() || add.isPending || change.isPending}>
            {project ? en.options.save : t.make}
          </button>
        </footer>
      </form>
    </Dialog>
  );
}

interface RemoveProps {
  project: Project;
  onClose: () => void;
}

export function RemoveProjectDialog({ project, onClose }: RemoveProps) {
  const remove = useRemoveProject();
  const [state, dispatch] = useAppState();
  const projects = useProjects().data ?? [];
  const branch = flat(treeOf(projects)).find((one) => one.project.id === project.id);
  const goes = new Set(branch && flat([branch]).map((one) => one.project.id));
  const submit = () =>
    remove.mutate(project, {
      onSuccess: () => {
        if (state.place?.project && goes.has(state.place.project))
          dispatch({ do: "go", place: null });
        if (
          state.workspace === "maps" &&
          typeof state.mapsIn === "number" &&
          goes.has(state.mapsIn)
        )
          dispatch({ do: "workspace", workspace: "maps", mapsIn: null });
        onClose();
      },
    });
  return (
    <Dialog title={t.removeTitle(project.name)} open onClose={onClose}>
      <p>{t.removeText}</p>
      <footer>
        <button type="button" className="plain" onClick={onClose}>
          {en.cancel}
        </button>
        <button type="button" className="danger" onClick={submit} disabled={remove.isPending}>
          {en.remove.submit}
        </button>
      </footer>
    </Dialog>
  );
}

interface FromFolders {
  source: number;
  folder: number | null;
  name: string;
  onClose: () => void;
}

/** A starting point for people who already have an order in their folders. */
export function FromFoldersDialog({ source, folder, name, onClose }: FromFolders) {
  const id = useId();
  const [levels, setLevels] = useState("");
  const make = useProjectFromFolders();
  const submit = (event: FormEvent) => {
    event.preventDefault();
    make.mutate(
      { source, folder, name, levels: levels === "" ? null : Number(levels) },
      { onSuccess: onClose },
    );
  };
  return (
    <Dialog title={t.fromTitle(name)} open onClose={onClose}>
      <form onSubmit={submit}>
        <p>{t.fromText}</p>
        <div className="field narrow">
          <label htmlFor={`${id}-levels`}>{t.levels}</label>
          <select
            id={`${id}-levels`}
            value={levels}
            onChange={(event) => setLevels(event.target.value)}
          >
            <option value="">{t.allLevels}</option>
            {[0, 1, 2, 3, 4].map((level) => (
              <option key={level} value={level}>
                {t.level(level)}
              </option>
            ))}
          </select>
        </div>
        <footer>
          <button type="button" className="plain" onClick={onClose}>
            {en.cancel}
          </button>
          <button type="submit" disabled={make.isPending}>
            {t.makeFrom}
          </button>
        </footer>
      </form>
    </Dialog>
  );
}
