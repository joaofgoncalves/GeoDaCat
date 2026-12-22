import { ChevronDown } from "lucide-react";
import { type ReactNode, useId } from "react";
import { setFolds, useFold } from "./Fold";
import { whenVisible } from "./whenVisible";

interface Props {
  id: Section;
  title: string;
  className?: string;
  tools?: ReactNode;
  children: ReactNode;
}

export type Section = "sources" | "services" | "projects" | "searches" | "filters";
const elementId = (id: Section) => `section-${id}`;

/** A part of the left panel that can be folded away, and stays so the next time. */
export function PanelSection({ id, title, className = "", tools, children }: Props) {
  const heading = useId();
  const [open, setOpen] = useFold(id);
  return (
    <section id={elementId(id)} className={`panel-section ${className}`} aria-labelledby={heading}>
      <header>
        <h2 id={heading}>
          <button type="button" aria-expanded={open} onClick={() => setOpen(!open)}>
            <ChevronDown size={13} /> {title}
          </button>
        </h2>
        {tools && <span className="tools">{tools}</span>}
      </header>
      {open && children}
    </section>
  );
}

/** Unfolds a section and brings it into sight. */
export function showSection(id: Section) {
  setFolds({ [id]: true });
  whenVisible(`#${elementId(id)}`, (section) => section.scrollIntoView());
}
