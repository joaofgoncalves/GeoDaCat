import * as Menu from "@radix-ui/react-dropdown-menu";
import * as Popover from "@radix-ui/react-popover";
import {
  Ellipsis,
  Eye,
  EyeOff,
  FolderInput,
  FolderMinus,
  MapPin,
  Pencil,
  Plus,
  Tag,
  X,
} from "lucide-react";
import { type ReactNode, useState } from "react";
import { en } from "../i18n/en";
import { useAccess } from "../network/access";
import { markedCount, selectionOf, useAppState } from "../state/state";
import { ChooseProject } from "./ChooseProject";
import { EditDialog } from "./EditDialog";
import { PlaceDialog } from "./PlaceDialog";
import { useChangeTags, useProjectItems, useSetAside, useTagsAmong } from "./queries";
import { TagInput } from "./TagInput";

const t = en.selection;

interface Props {
  total: number;
  children: ReactNode;
}

/** What can be done with the picked datasets. Lies over the foot of the results. */
export function SelectionBar({ total, children }: Props) {
  const [state, dispatch] = useAppState();
  const { may_change } = useAccess();
  const [editing, setEditing] = useState(false);
  const [placing, setPlacing] = useState(false);
  const items = useProjectItems();
  const count = markedCount(state, total);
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
      {count < total && (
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
      {children}
      {may_change && <More />}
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

/** What one needs seldom: correcting the guess about what is map data. */
function More() {
  const [state, dispatch] = useAppState();
  const setAside = useSetAside();
  const say = (aside: boolean) =>
    setAside.mutate(
      { what: selectionOf(state), aside },
      { onSuccess: () => aside && !state.pictures && dispatch({ do: "unmark" }) },
    );
  return (
    <Menu.Root>
      <Menu.Trigger className="icon-button" aria-label={t.more} title={t.more}>
        <Ellipsis size={15} />
      </Menu.Trigger>
      <Menu.Portal>
        <Menu.Content className="menu" side="top" align="end" sideOffset={8}>
          <Menu.Item onSelect={() => say(true)}>
            <EyeOff size={15} /> {t.hide}
          </Menu.Item>
          <Menu.Item onSelect={() => say(false)}>
            <Eye size={15} /> {t.keep}
          </Menu.Item>
        </Menu.Content>
      </Menu.Portal>
    </Menu.Root>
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
  const items = useProjectItems();
  return (
    <ChooseProject
      className="plain"
      count="datasets"
      onChoose={(project) =>
        project && items.mutate({ ...project, what: selectionOf(state), action: "add" })
      }
    >
      <FolderInput size={15} /> {t.project}
    </ChooseProject>
  );
}
