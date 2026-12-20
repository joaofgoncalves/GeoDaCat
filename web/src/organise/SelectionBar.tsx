import * as Popover from "@radix-ui/react-popover";
import { FolderInput, FolderMinus, ImageDown, MapPin, Pencil, Plus, Tag, X } from "lucide-react";
import { useState } from "react";
import { en, number } from "../i18n/en";
import { useAccess } from "../network/access";
import { selectionOf, useAppState } from "../state/state";
import { EditDialog } from "./EditDialog";
import { PlaceDialog } from "./PlaceDialog";
import { ProjectDialog } from "./ProjectDialogs";
import { flat, treeOf } from "./projectTree";
import { useChangeTags, useProjectItems, useProjects, useTagsAmong } from "./queries";
import { TagInput } from "./TagInput";

const t = en.selection;

/** What can be done with the picked datasets. Lies over the foot of the results. */
export function SelectionBar({ total, onExport }: { total: number; onExport: () => void }) {
  const [state, dispatch] = useAppState();
  const { may_change } = useAccess();
  const [editing, setEditing] = useState(false);
  const [placing, setPlacing] = useState(false);
  const items = useProjectItems();
  const count = state.allMarked ? total : state.marked.size;
  const project = state.place?.project;
  if (count === 0) return null;
  const what = selectionOf(state);
  const takeOut = () => {
    if (!project) return;
    const name = state.place?.trail.at(-1) ?? "";
    items.mutate(
      { id: project, name, what, action: "remove" },
      { onSuccess: () => dispatch({ do: "unmark" }) },
    );
  };
  return (
    <div className="selection-bar" role="toolbar" aria-label={t.label}>
      <strong aria-live="polite">{t.count(count)}</strong>
      {!state.allMarked && count < total && (
        <button type="button" className="text-button" onClick={() => dispatch({ do: "markAll" })}>
          {t.all(total)}
        </button>
      )}
      {may_change && (
        <>
          <TagsButton count={count} />
          <ProjectsButton />
          {project && (
            <button type="button" className="plain" onClick={takeOut}>
              <FolderMinus size={15} /> {t.takeOut}
            </button>
          )}
          <button type="button" className="plain" onClick={() => setEditing(true)}>
            <Pencil size={14} /> {t.edit}
          </button>
          <button type="button" className="plain" onClick={() => setPlacing(true)}>
            <MapPin size={14} /> {t.place}
          </button>
        </>
      )}
      <button type="button" className="plain" onClick={onExport}>
        <ImageDown size={15} /> {t.export}
      </button>
      <button
        type="button"
        className="icon-button"
        aria-label={t.clear}
        title={t.clear}
        onClick={() => dispatch({ do: "unmark" })}
      >
        <X size={15} />
      </button>
      {placing && <PlaceDialog what={what} count={count} onClose={() => setPlacing(false)} />}
      {editing && <EditDialog what={what} count={count} onClose={() => setEditing(false)} />}
    </div>
  );
}

function TagsButton({ count }: { count: number }) {
  return (
    <Popover.Root>
      <Popover.Trigger className="plain">
        <Tag size={14} /> {t.tags}
      </Popover.Trigger>
      <Popover.Portal>
        <Popover.Content className="popover tagging" side="top" sideOffset={8}>
          <TagsOfSelection count={count} />
        </Popover.Content>
      </Popover.Portal>
    </Popover.Root>
  );
}

function TagsOfSelection({ count }: { count: number }) {
  const [state] = useAppState();
  const what = selectionOf(state);
  const tags = useTagsAmong(what).data ?? [];
  const change = useChangeTags();
  const everywhere = tags.filter((tag) => tag.datasets === count).map((tag) => tag.name);
  return (
    <>
      <TagInput autoFocus has={everywhere} onAdd={(add) => change.mutate({ what, add })} />
      {tags.length > 0 && (
        <ul className="lines">
          {tags.map((tag) => (
            <li key={tag.id}>
              <span className="name">{tag.name}</span>
              <span className="count">{t.some(tag.datasets, count)}</span>
              {tag.datasets < count && (
                <button
                  type="button"
                  className="icon-button"
                  aria-label={t.giveAll(tag.name)}
                  title={t.giveAll(tag.name)}
                  onClick={() => change.mutate({ what, add: [tag.name] })}
                >
                  <Plus size={14} />
                </button>
              )}
              <button
                type="button"
                className="icon-button"
                aria-label={t.takeTag(tag.name)}
                title={t.takeTag(tag.name)}
                onClick={() => change.mutate({ what, remove: [tag.name] })}
              >
                <X size={14} />
              </button>
            </li>
          ))}
        </ul>
      )}
    </>
  );
}

function ProjectsButton() {
  const [state] = useAppState();
  const [open, setOpen] = useState(false);
  const [making, setMaking] = useState(false);
  const items = useProjectItems();
  const projects = flat(treeOf(useProjects().data ?? []));
  const add = (id: number, name: string) => {
    items.mutate({ id, name, what: selectionOf(state), action: "add" });
    setOpen(false);
  };
  return (
    <>
      <Popover.Root open={open} onOpenChange={setOpen}>
        <Popover.Trigger className="plain">
          <FolderInput size={15} /> {t.project}
        </Popover.Trigger>
        <Popover.Portal>
          <Popover.Content className="popover choosing" side="top" sideOffset={8}>
            {projects.map(({ project, depth }) => (
              <button
                key={project.id}
                type="button"
                style={{ paddingLeft: 8 + depth * 14 }}
                onClick={() => add(project.id, project.name)}
              >
                <span className="name">{project.name}</span>
                <span className="count">{number(project.datasets)}</span>
              </button>
            ))}
            <button
              type="button"
              className="new"
              onClick={() => {
                setOpen(false);
                setMaking(true);
              }}
            >
              <Plus size={14} /> {t.newProject}
            </button>
          </Popover.Content>
        </Popover.Portal>
      </Popover.Root>
      {making && <ProjectDialog onMade={add} onClose={() => setMaking(false)} />}
    </>
  );
}
