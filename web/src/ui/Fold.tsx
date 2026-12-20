import type { ReactNode } from "react";
import { stored } from "./stored";

/** What was opened or closed by hand. Everything else follows its own default. */
const folds = stored<Record<string, boolean>>("geodacat.folds", {});

export const setFolds = (changes: Record<string, boolean>) =>
  folds.set({ ...folds.get(), ...changes });

export const useFolds = () => folds.use();

export function useFold(id: string, otherwise = true): [boolean, (open: boolean) => void] {
  return [folds.use()[id] ?? otherwise, (open) => setFolds({ [id]: open })];
}

interface Props {
  /** Names the part in the memory of the browser. */
  id: string;
  className: string;
  open?: boolean;
  summary: ReactNode;
  children: ReactNode;
}

/** A part with a heading that can be folded away, and stays so the next time. */
export function Fold({ id, className, open: otherwise = true, summary, children }: Props) {
  const [open, setOpen] = useFold(id, otherwise);
  return (
    <details
      className={className}
      open={open}
      onToggle={(event) => {
        // A part inside this one reports here too.
        if (event.target !== event.currentTarget) return;
        if (event.currentTarget.open !== open) setOpen(event.currentTarget.open);
      }}
    >
      <summary>{summary}</summary>
      {children}
    </details>
  );
}
