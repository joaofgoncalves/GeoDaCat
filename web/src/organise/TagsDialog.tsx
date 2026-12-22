import { Check, Pencil, Trash2 } from "lucide-react";
import { type FormEvent, useState } from "react";
import type { Tag } from "../api/client";
import { en, number } from "../i18n/en";
import { Dialog } from "../ui/Dialog";
import { Problem } from "../ui/Problem";
import { useRemoveTag, useRenameTag, useTags } from "./queries";

const t = en.tags;

/** Renaming, joining and removing tags. */
export function TagsDialog({ onClose }: { onClose: () => void }) {
  const { data: tags, error } = useTags();
  return (
    <Dialog title={t.manage} open onClose={onClose}>
      <p className="quiet">{t.manageHint}</p>
      <Problem error={error} />
      {tags?.length === 0 && <p>{t.none}</p>}
      <ul className="lines">
        {tags?.map((tag) => (
          <Line key={tag.id} tag={tag} />
        ))}
      </ul>
    </Dialog>
  );
}

function Line({ tag }: { tag: Tag }) {
  const [name, setName] = useState<string | null>(null);
  const rename = useRenameTag();
  const remove = useRemoveTag();
  const submit = (event: FormEvent) => {
    event.preventDefault();
    const wanted = name?.trim();
    if (wanted && wanted !== tag.name) rename.mutate({ id: tag.id, name: wanted });
    setName(null);
  };
  if (name !== null) {
    return (
      <li>
        <form className="joined" onSubmit={submit}>
          <input
            aria-label={t.newName(tag.name)}
            value={name}
            // biome-ignore lint/a11y/noAutofocus: opened to fill in this field
            autoFocus
            onChange={(event) => setName(event.target.value)}
            onBlur={() => setName(null)}
          />
          <button
            type="submit"
            className="icon-button"
            aria-label={en.options.save}
            onMouseDown={(event) => event.preventDefault()}
          >
            <Check size={14} />
          </button>
        </form>
      </li>
    );
  }
  return (
    <li>
      <span className="name">{tag.name}</span>
      <span className="count">{number(tag.datasets)}</span>
      <button
        type="button"
        className="icon-button"
        aria-label={t.rename(tag.name)}
        title={t.rename(tag.name)}
        onClick={() => setName(tag.name)}
      >
        <Pencil size={14} />
      </button>
      <button
        type="button"
        className="icon-button"
        aria-label={t.remove(tag.name)}
        title={t.remove(tag.name)}
        onClick={() => remove.mutate(tag)}
      >
        <Trash2 size={14} />
      </button>
    </li>
  );
}
