import { Undo2 } from "lucide-react";
import { en, when } from "../i18n/en";
import { useAccess } from "../network/access";
import { Dialog } from "../ui/Dialog";
import { Problem } from "../ui/Problem";
import { useSteps, useUndo } from "./queries";
import { sayStep } from "./words";

const t = en.changes;

/** What was done last, with a way back. */
export function ChangesDialog({ onClose }: { onClose: () => void }) {
  const { data: steps, error } = useSteps();
  const undo = useUndo();
  const { may_change } = useAccess();
  return (
    <Dialog title={t.title} open onClose={onClose}>
      <p className="quiet">{t.hint}</p>
      <Problem error={error} />
      {steps?.length === 0 && <p>{t.none}</p>}
      <ul className="lines steps-done">
        {steps?.map((step) => (
          <li key={step.id} className={step.undone_at ? "faded" : undefined}>
            <span className="name">
              {sayStep(step)}
              <small>{when(step.made_at)}</small>
            </span>
            {step.undone_at ? (
              <span className="quiet">{t.isUndone}</span>
            ) : (
              may_change && (
                <button
                  type="button"
                  className="plain"
                  disabled={undo.isPending}
                  onClick={() => undo.mutate(step.id)}
                >
                  <Undo2 size={14} /> {t.undo}
                </button>
              )
            )}
          </li>
        ))}
      </ul>
    </Dialog>
  );
}
