import { Plus } from "lucide-react";
import { useState } from "react";
import { en } from "../i18n/en";
import { useAccess } from "../network/access";
import { PanelSection } from "../ui/PanelSection";
import { Opened } from "../ui/useOpened";
import { ProjectDialog } from "./ProjectDialogs";
import { ProjectTree } from "./Projects";
import { useProjects } from "./queries";

const t = en.projects;

export function ProjectsPanel() {
  const projects = useProjects().data;
  const { may_change } = useAccess();
  const opened = useState<ReadonlySet<string>>(new Set());
  if (!projects || (projects.length === 0 && !may_change)) return null;
  return (
    <PanelSection id="projects" title={t.title} tools={may_change && <NewProject />}>
      <Opened value={opened}>
        {projects.length === 0 ? (
          <p className="quiet pad">{t.empty}</p>
        ) : (
          <ul className="tree">
            <ProjectTree projects={projects} of="data" />
          </ul>
        )}
      </Opened>
    </PanelSection>
  );
}

/** The plus in the heading of a list of projects. */
export function NewProject() {
  const [making, setMaking] = useState(false);
  return (
    <>
      <button
        type="button"
        className="icon-button"
        aria-label={t.new}
        title={t.new}
        onClick={() => setMaking(true)}
      >
        <Plus size={14} />
      </button>
      {making && <ProjectDialog onClose={() => setMaking(false)} />}
    </>
  );
}
