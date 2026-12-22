import { Plus, Undo2, X } from "lucide-react";
import type { Tag } from "../api/client";
import { en } from "../i18n/en";

const t = en.selection;

/** What shall happen to tags when a form is saved. */
export interface TagPlan {
  add: string[];
  remove: string[];
}

export const NO_PLAN: TagPlan = { add: [], remove: [] };
const same = (a: string, b: string) => a.toLocaleLowerCase() === b.toLocaleLowerCase();
const without = (names: string[], name: string) => names.filter((one) => !same(one, name));

export const adding = ({ add, remove }: TagPlan, names: string[]): TagPlan => ({
  add: [...names.reduce(without, add), ...names],
  remove: names.reduce(without, remove),
});

export const removing = ({ add, remove }: TagPlan, name: string, isThere: boolean): TagPlan => ({
  add: without(add, name),
  remove: isThere ? [...without(remove, name), name] : remove,
});

/** The plan without any word about this tag. */
export const forgetting = ({ add, remove }: TagPlan, name: string): TagPlan => ({
  add: without(add, name),
  remove: without(remove, name),
});

interface Props {
  tags: Tag[];
  /** How many datasets there are. */
  count: number;
  plan?: TagPlan;
  onGive: (name: string) => void;
  onTake: (name: string) => void;
  onForget?: (name: string) => void;
}

/** The tags of several datasets: on how many each is, to give it to all or take it away. */
export function TagLines({ tags, count, plan = NO_PLAN, onGive, onTake, onForget }: Props) {
  const isIn = (names: string[], name: string) => names.some((one) => same(one, name));
  const fresh = plan.add.filter((name) => !tags.some((tag) => same(tag.name, name)));
  if (tags.length + fresh.length === 0) return null;
  const lines = [
    ...fresh.map((name) => ({ name, datasets: 0 })),
    ...tags.map(({ name, datasets }) => ({ name, datasets })),
  ];
  return (
    <ul className="lines">
      {lines.map(({ name, datasets }) => {
        const isGiven = isIn(plan.add, name);
        const isTaken = isIn(plan.remove, name);
        return (
          <li key={name} className={isTaken ? "taken" : isGiven ? "given" : undefined}>
            <span className="name">{name}</span>
            <span className="count">
              {isTaken ? t.willGo : isGiven ? t.willBeOnAll : t.some(datasets, count)}
            </span>
            {isGiven || isTaken ? (
              <button
                type="button"
                className="icon-button"
                aria-label={t.leaveTag(name)}
                title={t.leaveTag(name)}
                onClick={() => onForget?.(name)}
              >
                <Undo2 size={14} />
              </button>
            ) : (
              <>
                {datasets < count && (
                  <button
                    type="button"
                    className="icon-button"
                    aria-label={t.giveAll(name)}
                    title={t.giveAll(name)}
                    onClick={() => onGive(name)}
                  >
                    <Plus size={14} />
                  </button>
                )}
                <button
                  type="button"
                  className="icon-button"
                  aria-label={t.takeTag(name)}
                  title={t.takeTag(name)}
                  onClick={() => onTake(name)}
                >
                  <X size={14} />
                </button>
              </>
            )}
          </li>
        );
      })}
    </ul>
  );
}
