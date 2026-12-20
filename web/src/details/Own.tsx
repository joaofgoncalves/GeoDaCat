import { SquareStack, X } from "lucide-react";
import type { Details } from "../api/client";
import { en } from "../i18n/en";
import { useAccess } from "../network/access";
import { useChangeTags, useProjectItems } from "../organise/queries";
import { TagInput } from "../organise/TagInput";
import { placeOf, useAppState } from "../state/state";

const t = en.details;

/** What users have added to a dataset: their words about it, its tags and its projects. */
export function Own({ dataset }: { dataset: Details }) {
  const { may_change } = useAccess();
  const { own, tags, projects } = dataset;
  const texts = (["description", "credit", "licence"] as const).filter((field) => own[field]);
  const isEmpty = tags.length + projects.length + texts.length === 0 && !own.link;
  if (isEmpty && !may_change) return null;
  return (
    <div className="own">
      {(texts.length > 0 || own.link) && (
        <dl className="facts stacked">
          {texts.map((field) => (
            <div key={field}>
              <dt>{en.edit.fields[field]}</dt>
              <dd>{own[field]}</dd>
            </div>
          ))}
          {own.link && (
            <div>
              <dt>{en.edit.fields.link}</dt>
              <dd>
                <a href={own.link} target="_blank" rel="noreferrer">
                  {own.link}
                </a>
              </dd>
            </div>
          )}
        </dl>
      )}
      <TagsOf dataset={dataset} />
      {projects.length > 0 && <ProjectsOf dataset={dataset} />}
    </div>
  );
}

function TagsOf({ dataset: { uid, tags } }: { dataset: Details }) {
  const { may_change } = useAccess();
  const [, dispatch] = useAppState();
  const change = useChangeTags();
  const what = { uids: [uid] };
  return (
    <section className="own-tags" aria-label={en.tags.title}>
      {tags.map((tag) => (
        <span key={tag} className="tag">
          <button
            type="button"
            title={t.showTag(tag)}
            onClick={() => dispatch({ do: "choose", facet: "tag", values: [tag] })}
          >
            {tag}
          </button>
          {may_change && (
            <button
              type="button"
              aria-label={en.selection.takeTag(tag)}
              onClick={() => change.mutate({ what, remove: [tag] })}
            >
              <X size={11} />
            </button>
          )}
        </span>
      ))}
      {may_change && <TagInput has={tags} onAdd={(add) => change.mutate({ what, add })} />}
    </section>
  );
}

function ProjectsOf({ dataset: { uid, projects } }: { dataset: Details }) {
  const { may_change } = useAccess();
  const [, dispatch] = useAppState();
  const items = useProjectItems();
  return (
    <ul className="own-projects" aria-label={en.projects.title}>
      {projects.map(({ id, trail }) => (
        <li key={id}>
          <button type="button" onClick={() => dispatch({ do: "go", place: placeOf(id, trail) })}>
            <SquareStack size={14} /> {trail.join(" / ")}
          </button>
          {may_change && (
            <button
              type="button"
              className="icon-button"
              aria-label={t.leave(trail.join(" / "))}
              title={t.leave(trail.join(" / "))}
              onClick={() =>
                items.mutate({
                  id,
                  name: trail.at(-1) ?? "",
                  what: { uids: [uid] },
                  action: "remove",
                })
              }
            >
              <X size={12} />
            </button>
          )}
        </li>
      ))}
    </ul>
  );
}
