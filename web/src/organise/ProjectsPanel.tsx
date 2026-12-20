import * as Menu from "@radix-ui/react-dropdown-menu";
import { Ellipsis, Plus, SquareStack } from "lucide-react";
import { useState } from "react";
import { en } from "../i18n/en";
import { useAccess } from "../network/access";
import { placeOf, useAppState } from "../state/state";
import { PanelSection } from "../ui/PanelSection";
import { TreeRow } from "../ui/TreeRow";
import { Opened, useOpened } from "../ui/useOpened";
import { dragProject, useDrop } from "./drag";
import { ProjectDialog, RemoveProjectDialog } from "./ProjectDialogs";
import { type Branch, treeOf } from "./projectTree";
import { useChangeProject, useProjectItems, useProjects } from "./queries";

const t = en.projects;

export function ProjectsPanel() {
  const projects = useProjects().data;
  const { may_change } = useAccess();
  const [making, setMaking] = useState(false);
  const opened = useState<ReadonlySet<string>>(new Set());
  if (!projects || (projects.length === 0 && !may_change)) return null;
  const add = may_change && (
    <button
      type="button"
      className="icon-button"
      aria-label={t.new}
      title={t.new}
      onClick={() => setMaking(true)}
    >
      <Plus size={14} />
    </button>
  );
  return (
    <PanelSection id="projects" title={t.title} tools={add}>
      <Opened value={opened}>
        {projects.length === 0 ? (
          <p className="quiet pad">{t.empty}</p>
        ) : (
          <ul className="tree">
            {treeOf(projects).map((branch) => (
              <Node key={branch.project.id} branch={branch} />
            ))}
          </ul>
        )}
      </Opened>
      {making && <ProjectDialog onClose={() => setMaking(false)} />}
    </PanelSection>
  );
}

function Node({ branch }: { branch: Branch }) {
  const { project, depth, trail, children } = branch;
  const [state, dispatch] = useAppState();
  const { may_change } = useAccess();
  const [open, toggle, show] = useOpened(String(project.id));
  const [dialog, setDialog] = useState<"edit" | "add" | "remove" | null>(null);
  const items = useProjectItems();
  const move = useChangeProject();
  const projects = useProjects().data;
  const close = () => setDialog(null);
  const drop = useDrop(
    (what) => items.mutate({ id: project.id, name: project.name, what, action: "add" }),
    (id) => {
      const moved = projects?.find((one) => one.id === id);
      if (!moved || id === project.id || moved.parent_id === project.id) return;
      const { name, description } = moved;
      move.mutate({ id, name, description, parent_id: project.id }, { onSuccess: show });
    },
  );
  return (
    <li>
      <TreeRow
        icon={<SquareStack size={15} />}
        name={project.name}
        title={project.description || undefined}
        count={project.datasets}
        current={state.place?.project === project.id}
        onSelect={() => dispatch({ do: "go", place: placeOf(project.id, trail) })}
        depth={depth}
        open={open}
        onToggle={children.length > 0 ? toggle : undefined}
        drop={may_change ? drop : undefined}
        drag={may_change ? (event) => dragProject(event, project.id) : undefined}
      >
        {may_change && (
          <Menu.Root>
            <Menu.Trigger
              className="icon-button row-menu"
              aria-label={en.sources.actions(project.name)}
              title={en.sources.actions(project.name)}
            >
              <Ellipsis size={15} />
            </Menu.Trigger>
            <Menu.Portal>
              <Menu.Content className="menu" align="start">
                <Menu.Item onSelect={() => setDialog("edit")}>{t.change}</Menu.Item>
                <Menu.Item onSelect={() => setDialog("add")}>{t.newInside}</Menu.Item>
                <Menu.Separator />
                <Menu.Item onSelect={() => setDialog("remove")}>{en.sources.remove}</Menu.Item>
              </Menu.Content>
            </Menu.Portal>
          </Menu.Root>
        )}
      </TreeRow>
      {open && children.length > 0 && (
        <ul>
          {children.map((child) => (
            <Node key={child.project.id} branch={child} />
          ))}
        </ul>
      )}
      {dialog === "edit" && <ProjectDialog project={project} onClose={close} />}
      {dialog === "add" && <ProjectDialog parent={project.id} onMade={show} onClose={close} />}
      {dialog === "remove" && <RemoveProjectDialog project={project} onClose={close} />}
    </li>
  );
}
