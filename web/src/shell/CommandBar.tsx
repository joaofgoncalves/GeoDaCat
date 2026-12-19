import * as Menu from "@radix-ui/react-dropdown-menu";
import { EllipsisVertical, FolderPlus, Search, X } from "lucide-react";
import { useEffect, useState } from "react";
import type { Kind } from "../api/client";
import { useResults, useSources } from "../api/queries";
import { en, number } from "../i18n/en";
import { useAppState } from "../state/state";
import { KindIcon } from "../ui/KindIcon";

const t = en.command;
const KINDS: Kind[] = ["raster", "vector", "table"];
const PAUSE = 200; // milliseconds without typing before the results follow

export function CommandBar(props: { onAdd: () => void; onSystemCheck: () => void }) {
  const hasSources = (useSources().data?.length ?? 0) > 0;
  return (
    <header className="command-bar">
      <img src="/icon.svg" alt="" width={20} height={20} />
      <h1>{en.app}</h1>
      {hasSources && <Filters />}
      <span className="spacer" />
      {hasSources && (
        <button type="button" onClick={props.onAdd}>
          <FolderPlus size={15} /> {t.addFolder}
        </button>
      )}
      <Menu.Root>
        <Menu.Trigger className="icon-button" aria-label={t.menu} title={t.menu}>
          <EllipsisVertical size={16} />
        </Menu.Trigger>
        <Menu.Portal>
          <Menu.Content className="menu" align="end">
            <Menu.Item onSelect={props.onSystemCheck}>{t.systemCheck}</Menu.Item>
          </Menu.Content>
        </Menu.Portal>
      </Menu.Root>
    </header>
  );
}

function Filters() {
  const [state, dispatch] = useAppState();
  const { kinds } = useResults(0, 0);
  const [text, setText] = useState(state.text);
  useEffect(() => setText(state.text), [state.text]);
  useEffect(() => {
    if (text === state.text) return;
    const timer = setTimeout(() => dispatch({ do: "filter", text }), PAUSE);
    return () => clearTimeout(timer);
  }, [text, state.text, dispatch]);
  return (
    <>
      <div className="search">
        <Search size={15} />
        <input
          type="search"
          value={text}
          placeholder={t.filter}
          aria-label={t.filter}
          spellCheck={false}
          onChange={(e) => setText(e.target.value)}
        />
        {text && (
          <button
            type="button"
            className="icon-button"
            aria-label={t.clear}
            onClick={() => setText("")}
          >
            <X size={14} />
          </button>
        )}
      </div>
      <fieldset className="kinds">
        <legend className="hidden">{t.show}</legend>
        {KINDS.filter((kind) => kinds[kind] || state.kinds.includes(kind)).map((kind) => (
          <button
            key={kind}
            type="button"
            className="chip"
            aria-pressed={state.kinds.includes(kind)}
            onClick={() => dispatch({ do: "toggleKind", kind })}
          >
            <KindIcon kind={kind} size={14} />
            {en.kinds[kind]}
            <span className="count">{number(kinds[kind] ?? 0)}</span>
          </button>
        ))}
      </fieldset>
    </>
  );
}
