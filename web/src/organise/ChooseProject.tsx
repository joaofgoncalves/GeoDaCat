import * as Popover from "@radix-ui/react-popover";
import { Check, Plus } from "lucide-react";
import { type ReactNode, useState } from "react";
import { en, number } from "../i18n/en";
import { ProjectDialog } from "./ProjectDialogs";
import { flat, treeOf } from "./projectTree";
import { useProjects } from "./queries";

export interface Chosen {
  id: number;
  name: string;
}

interface Props {
  className: string;
  label?: string;
  count: "datasets" | "maps";
  side?: "top" | "bottom";
  /** The project it is in now. Undefined where that has no meaning. */
  current?: number | null;
  /** Null takes it out of its project; only offered together with `current`. */
  onChoose: (project: Chosen | null) => void;
  children: ReactNode;
}

/** A button that asks for a project, or makes one on the way. */
export function ChooseProject(props: Props) {
  const { className, label, count, side = "top", current, onChoose, children } = props;
  const [open, setOpen] = useState(false);
  const [making, setMaking] = useState(false);
  const projects = flat(treeOf(useProjects().data ?? []));
  const choose = (project: Chosen | null) => {
    setOpen(false);
    onChoose(project);
  };
  return (
    <>
      <Popover.Root open={open} onOpenChange={setOpen}>
        <Popover.Trigger className={className} aria-label={label} title={label}>
          {children}
        </Popover.Trigger>
        <Popover.Portal>
          <Popover.Content className="popover choosing" side={side} sideOffset={8}>
            {current != null && (
              <button type="button" className="out" onClick={() => choose(null)}>
                <span className="name">{en.maps.takeOut}</span>
              </button>
            )}
            {projects.map(({ project, depth }) => (
              <button
                key={project.id}
                type="button"
                aria-current={project.id === current ? "true" : undefined}
                style={{ paddingLeft: 8 + depth * 14 }}
                onClick={() => choose(project)}
              >
                <span className="name">{project.name}</span>
                {project.id === current ? (
                  <Check size={14} aria-hidden="true" />
                ) : (
                  <span className="count">{number(project[count])}</span>
                )}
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
              <Plus size={14} /> {en.selection.newProject}
            </button>
          </Popover.Content>
        </Popover.Portal>
      </Popover.Root>
      {making && (
        <ProjectDialog
          onMade={(id, name) => onChoose({ id, name })}
          onClose={() => setMaking(false)}
        />
      )}
    </>
  );
}
