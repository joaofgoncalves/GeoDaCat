import * as Menu from "@radix-ui/react-dropdown-menu";
import {
  BookOpen,
  ChevronDown,
  Database,
  EllipsisVertical,
  FolderOpen,
  FolderPlus,
  Globe,
  History,
  Info,
  Plus,
  Power,
  Settings,
  Sparkles,
} from "lucide-react";
import type { Kind } from "../api/client";
import { useAddExample, useResults, useSources } from "../api/queries";
import { en, number } from "../i18n/en";
import { useAccess } from "../network/access";
import { useAppState } from "../state/state";
import { useProgram, useQuit } from "../system/program";
import { KindIcon } from "../ui/KindIcon";
import { SearchBox } from "./SearchBox";

const t = en.command;
const KINDS: Kind[] = ["raster", "vector", "pointcloud", "mesh", "cad", "project", "table"];

export interface Adding {
  onAdd: () => void;
  onDatabase: () => void;
  onService: () => void;
}

interface Props extends Adding {
  onChanges: () => void;
  onSettings: () => void;
  onGuide: () => void;
  onAbout: () => void;
}

export function CommandBar(props: Props) {
  const { is_host, may_change } = useAccess();
  const canQuit = useProgram().data?.can_quit ?? false;
  const quit = useQuit();
  const [state, dispatch] = useAppState();
  const hasSources = (useSources().data?.length ?? 0) > 0;
  return (
    <header className="command-bar">
      <Skip />
      <img src="/icon-small.svg" alt="" width={20} height={20} />
      <h1 title={en.fullName}>{en.app}</h1>
      <Workspaces />
      {hasSources && state.workspace === "data" && (
        <>
          <SearchBox />
          <Kinds />
        </>
      )}
      <span className="spacer" />
      {hasSources && may_change && state.workspace === "data" && <AddButton {...props} />}
      <Menu.Root>
        <Menu.Trigger className="icon-button" aria-label={t.menu} title={t.menu}>
          <EllipsisVertical size={16} />
        </Menu.Trigger>
        <Menu.Portal>
          <Menu.Content className="menu" align="end" sideOffset={6}>
            <Menu.Item onSelect={props.onChanges}>
              <History size={15} /> {t.changes}
            </Menu.Item>
            {!is_host && (
              <Menu.Item onSelect={() => dispatch({ do: "client", uid: "" })}>
                <FolderOpen size={15} /> {en.client.menu}
              </Menu.Item>
            )}
            <Menu.Item onSelect={props.onSettings}>
              <Settings size={15} /> {t.settings} <kbd>Ctrl ,</kbd>
            </Menu.Item>
            <Menu.Separator />
            <Menu.Item onSelect={props.onGuide}>
              <BookOpen size={15} /> {t.guide} <kbd>F1</kbd>
            </Menu.Item>
            <Menu.Item onSelect={props.onAbout}>
              <Info size={15} /> {t.about}
            </Menu.Item>
            {canQuit && (
              <>
                <Menu.Separator />
                <Menu.Item onSelect={() => quit.mutate()}>
                  <Power size={15} /> {en.quit.now}
                </Menu.Item>
              </>
            )}
          </Menu.Content>
        </Menu.Portal>
      </Menu.Root>
    </header>
  );
}

/** What a catalogue can hold. Guests can add folders only, so they need no menu. */
function AddButton({ onAdd, onDatabase, onService }: Adding) {
  const { is_host } = useAccess();
  if (!is_host) {
    return (
      <button type="button" onClick={onAdd}>
        <FolderPlus size={15} /> {t.addFolder}
      </button>
    );
  }
  const { folder, database, service, example } = t.adding;
  const [, dispatch] = useAppState();
  const island = useAddExample();
  const hasIsland = useSources().data?.some((source) => source.name === example.name);
  const addIsland = () =>
    island.mutate(undefined, {
      onError: (error) => dispatch({ do: "notify", text: error.message, bad: true }),
    });
  return (
    <Menu.Root>
      <Menu.Trigger className="add-button" disabled={island.isPending}>
        <Plus size={15} /> {t.add} <ChevronDown size={14} />
      </Menu.Trigger>
      <Menu.Portal>
        <Menu.Content className="menu explained" align="end" sideOffset={6}>
          {(
            [
              [folder, FolderPlus, onAdd],
              [database, Database, onDatabase],
              [service, Globe, onService],
              ...(hasIsland ? [] : ([[example, Sparkles, addIsland]] as const)),
            ] as const
          ).map(([{ name, text }, Icon, onSelect]) => (
            <Menu.Item key={name} onSelect={onSelect}>
              <Icon size={18} />
              <span>
                {name}
                <small>{text}</small>
              </span>
            </Menu.Item>
          ))}
        </Menu.Content>
      </Menu.Portal>
    </Menu.Root>
  );
}

/** The first stop of the Tab key. The results are 90 stops away otherwise. */
function Skip() {
  const [state] = useAppState();
  const editing = state.workspace === "maps" && state.map !== null;
  const [name, target] = editing
    ? [en.composer.skip, ".page-frame"]
    : state.workspace === "maps"
      ? [en.composer.skipToMaps, ".map-card-open"]
      : [t.skip, "[role=listbox]"];
  return (
    <button
      type="button"
      className="skip"
      onClick={() => document.querySelector<HTMLElement>(`main ${target}`)?.focus()}
    >
      {name}
    </button>
  );
}

/** Finding data, or making maps with it. */
function Workspaces() {
  const [state, dispatch] = useAppState();
  return (
    <fieldset className="segments workspaces">
      <legend className="hidden">{en.composer.workspaces}</legend>
      {(["data", "maps"] as const).map((one) => (
        <button
          key={one}
          type="button"
          className="toggle"
          aria-pressed={state.workspace === one}
          onClick={() =>
            dispatch({ do: "workspace", workspace: one, map: one === "maps" ? state.map : null })
          }
        >
          {en.composer.workspace[one]}
        </button>
      ))}
    </fieldset>
  );
}

function Kinds() {
  const [state, dispatch] = useAppState();
  const { facets } = useResults(0, 0);
  const chosen = state.choices.kind ?? [];
  const countOf = (kind: Kind) => facets?.kind?.find((entry) => entry.value === kind)?.count ?? 0;
  return (
    <fieldset className="kinds">
      <legend className="hidden">{t.show}</legend>
      {KINDS.filter((kind) => countOf(kind) > 0 || chosen.includes(kind)).map((kind) => (
        <button
          key={kind}
          type="button"
          className="chip"
          aria-pressed={chosen.includes(kind)}
          onClick={() => dispatch({ do: "toggle", facet: "kind", value: kind })}
        >
          <KindIcon kind={kind} size={14} />
          {en.kinds[kind]}
          <span className="count">{number(countOf(kind))}</span>
        </button>
      ))}
    </fieldset>
  );
}
