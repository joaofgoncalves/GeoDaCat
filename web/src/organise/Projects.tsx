import * as Menu from "@radix-ui/react-dropdown-menu";
import { Ellipsis, SquareStack } from "lucide-react";
import { useState } from "react";
import type { Project } from "../api/client";
import { en } from "../i18n/en";
import { useAccess } from "../network/access";
import { placeOf, useAppState } from "../state/state";
import { TreeRow } from "../ui/TreeRow";
import { useOpened } from "../ui/useOpened";
import { dragProject, useDrop } from "./drag";
import { ProjectDialog, RemoveProjectDialog } from "./ProjectDialogs";
import { type Branch, treeOf } from "./projectTree";
import { useChangeProject, useMoveMaps, useProjectItems, useProjects } from "./queries";

const t = en.projects;

interface Props {
  projects: Project[];
  /** What is looked for in the projects: their data, or their maps. */
  of: "data" | "maps";
}

/** The projects of the user, one below the other. */
export function ProjectTree({ projects, of }: Props) {
  return treeOf(projects).map((branch) => <Node key={branch.project.id} branch={branch} of={of} />);
}

function Node({ branch, of }: { branch: Branch; of: Props["of"] }) {
  const { project, depth, trail, children } = branch;
  const [state, dispatch] = useAppState();
  const { may_change } = useAccess();
  const [open, toggle, show] = useOpened(String(project.id));
  const [dialog, setDialog] = useState<"edit" | "add" | "remove" | null>(null);
  const items = useProjectItems();
  const moveMaps = useMoveMaps();
  const move = useChangeProject();
  const projects = useProjects().data;
  const close = () => setDialog(null);
  const ofMaps = of === "maps";
  const showData = () => {
    dispatch({ do: "go", place: placeOf(project.id, trail) });
    if (ofMaps) dispatch({ do: "workspace", workspace: "data" });
  };
  const showMaps = () => dispatch({ do: "workspace", workspace: "maps", mapsIn: project.id });
  const drop = useDrop({
    datasets: ofMaps
      ? undefined
      : (what) => items.mutate({ id: project.id, name: project.name, what, action: "add" }),
    maps: ofMaps ? (maps) => moveMaps.mutate({ maps, project }) : undefined,
    project: (id) => {
      const moved = projects?.find((one) => one.id === id);
      if (!moved || id === project.id || moved.parent_id === project.id) return;
      const { name, description } = moved;
      move.mutate({ id, name, description, parent_id: project.id }, { onSuccess: show });
    },
  });
  return (
    <li>
      <TreeRow
        icon={<SquareStack size={15} />}
        name={project.name}
        title={project.description || undefined}
        count={ofMaps ? project.maps : project.datasets}
        current={(ofMaps ? state.mapsIn : state.place?.project) === project.id}
        onSelect={ofMaps ? showMaps : showData}
        depth={depth}
        open={open}
        onToggle={children.length > 0 ? toggle : undefined}
        drop={may_change ? drop : undefined}
        drag={may_change ? (event) => dragProject(event, project.id) : undefined}
      >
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
              <Menu.Item onSelect={ofMaps ? showData : showMaps}>
                {ofMaps ? t.showData(project.datasets) : t.showMaps(project.maps)}
              </Menu.Item>
              {may_change && (
                <>
                  <Menu.Separator />
                  <Menu.Item onSelect={() => setDialog("edit")}>{t.change}</Menu.Item>
                  <Menu.Item onSelect={() => setDialog("add")}>{t.newInside}</Menu.Item>
                  <Menu.Separator />
                  <Menu.Item onSelect={() => setDialog("remove")}>{en.sources.remove}</Menu.Item>
                </>
              )}
            </Menu.Content>
          </Menu.Portal>
        </Menu.Root>
      </TreeRow>
      {open && children.length > 0 && (
        <ul>
          {children.map((child) => (
            <Node key={child.project.id} branch={child} of={of} />
          ))}
        </ul>
      )}
      {dialog === "edit" && <ProjectDialog project={project} onClose={close} />}
      {dialog === "add" && <ProjectDialog parent={project.id} onMade={show} onClose={close} />}
      {dialog === "remove" && <RemoveProjectDialog project={project} onClose={close} />}
    </li>
  );
}
