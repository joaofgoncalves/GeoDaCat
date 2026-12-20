import * as Menu from "@radix-ui/react-dropdown-menu";
import { Ellipsis, Search as SearchIcon } from "lucide-react";
import { type FormEvent, useId, useState } from "react";
import type { SavedSearch } from "../api/client";
import { en } from "../i18n/en";
import { useAccess } from "../network/access";
import { searchOf } from "../state/saved";
import { isFiltered, useAppState } from "../state/state";
import { Dialog } from "../ui/Dialog";
import { PanelSection } from "../ui/PanelSection";
import { TreeRow } from "../ui/TreeRow";
import { useChangeSearch, useRemoveSearch, useSearches } from "./queries";

const t = en.searches;

/** Searches that always show what matches now. Without any, there is nothing to see. */
export function SavedSearches() {
  const searches = useSearches().data;
  if (!searches?.length) return null;
  return (
    <PanelSection id="searches" title={t.title}>
      <ul className="tree">
        {searches.map((search) => (
          <Line key={search.id} search={search} />
        ))}
      </ul>
    </PanelSection>
  );
}

function Line({ search }: { search: SavedSearch }) {
  const [state, dispatch] = useAppState();
  const { may_change } = useAccess();
  const [renaming, setRenaming] = useState(false);
  const change = useChangeSearch();
  const remove = useRemoveSearch();
  const { id, name } = search;
  const open = () => {
    const found = searchOf(search);
    if (found) dispatch({ do: "restore", search: found });
    else dispatch({ do: "notify", text: t.gone, bad: true });
  };
  return (
    <li>
      <TreeRow
        icon={<SearchIcon size={14} />}
        name={name}
        title={search.query ? undefined : t.gone}
        count={search.datasets}
        current={false}
        onSelect={open}
      >
        {may_change && (
          <Menu.Root>
            <Menu.Trigger
              className="icon-button row-menu"
              aria-label={en.sources.actions(name)}
              title={en.sources.actions(name)}
            >
              <Ellipsis size={15} />
            </Menu.Trigger>
            <Menu.Portal>
              <Menu.Content className="menu" align="start">
                <Menu.Item onSelect={() => setRenaming(true)}>{t.rename}</Menu.Item>
                <Menu.Item
                  disabled={!isFiltered(state) && !state.place}
                  onSelect={() => change.mutate({ id, name, replace: true })}
                >
                  {t.replace}
                </Menu.Item>
                <Menu.Separator />
                <Menu.Item onSelect={() => remove.mutate(search)}>{t.remove}</Menu.Item>
              </Menu.Content>
            </Menu.Portal>
          </Menu.Root>
        )}
      </TreeRow>
      {renaming && (
        <NameDialog
          title={t.rename}
          name={name}
          onSave={(rename) => change.mutate({ id, name, rename })}
          onClose={() => setRenaming(false)}
        />
      )}
    </li>
  );
}

interface NameProps {
  title: string;
  name: string;
  hint?: string;
  onSave: (name: string) => void;
  onClose: () => void;
}

export function NameDialog({ title, name: before, hint, onSave, onClose }: NameProps) {
  const id = useId();
  const [name, setName] = useState(before);
  const submit = (event: FormEvent) => {
    event.preventDefault();
    onSave(name.trim());
    onClose();
  };
  return (
    <Dialog title={title} open onClose={onClose}>
      <form onSubmit={submit}>
        {hint && <p className="quiet">{hint}</p>}
        <div className="field">
          <label htmlFor={id}>{en.options.name}</label>
          <input
            id={id}
            value={name}
            autoFocus
            onChange={(event) => setName(event.target.value)}
            onFocus={(event) => event.target.select()}
          />
        </div>
        <footer>
          <button type="button" className="plain" onClick={onClose}>
            {en.cancel}
          </button>
          <button type="submit" disabled={!name.trim()}>
            {en.options.save}
          </button>
        </footer>
      </form>
    </Dialog>
  );
}
