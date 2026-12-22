import * as Menu from "@radix-ui/react-dropdown-menu";
import { Check, EllipsisVertical, FolderPlus } from "lucide-react";
import type { Kind } from "../api/client";
import { useResults, useSources } from "../api/queries";
import { en, number } from "../i18n/en";
import { useAccess } from "../network/access";
import { useAppState } from "../state/state";
import { KindIcon } from "../ui/KindIcon";
import { chosenTheme, type Theme } from "../ui/theme";
import { SearchBox } from "./SearchBox";

const t = en.command;
const KINDS: Kind[] = ["raster", "vector", "pointcloud", "mesh", "cad", "project", "table"];

interface Props {
  onAdd: () => void;
  onDatabase: () => void;
  onService: () => void;
  onNetwork: () => void;
  onBackups: () => void;
  onChanges: () => void;
  onConnect: () => void;
  onGuide: () => void;
  onAbout: () => void;
}

export function CommandBar(props: Props) {
  const { is_host, may_change } = useAccess();
  const [state, dispatch] = useAppState();
  const theme = chosenTheme.use();
  const hasSources = (useSources().data?.length ?? 0) > 0;
  return (
    <header className="command-bar">
      <Skip />
      <img src="/icon.svg" alt="" width={20} height={20} />
      <h1 title={en.fullName}>{en.app}</h1>
      <Workspaces />
      {hasSources && state.workspace === "data" && (
        <>
          <SearchBox />
          <Kinds />
        </>
      )}
      <span className="spacer" />
      {hasSources && may_change && state.workspace === "data" && (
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
            {is_host && <Menu.Item onSelect={props.onDatabase}>{t.addDatabase}</Menu.Item>}
            {is_host && <Menu.Item onSelect={props.onService}>{t.addService}</Menu.Item>}
            <Menu.Item onSelect={props.onChanges}>{t.changes}</Menu.Item>
            {is_host && <Menu.Item onSelect={props.onBackups}>{t.backups}</Menu.Item>}
            <Menu.Separator />
            {is_host ? (
              <Menu.Item onSelect={props.onNetwork}>{t.network}</Menu.Item>
            ) : (
              <Menu.Item onSelect={() => dispatch({ do: "client", uid: "" })}>
                {en.client.menu}
              </Menu.Item>
            )}
            <Menu.Item onSelect={props.onConnect}>{en.connect.menu}</Menu.Item>
            <Menu.Separator />
            <Menu.Label className="label">{t.look}</Menu.Label>
            <Menu.RadioGroup value={theme} onValueChange={(one) => chosenTheme.set(one as Theme)}>
              {(["light", "dark", "system"] as const).map((one) => (
                <Menu.RadioItem key={one} value={one}>
                  <span className="mark">
                    <Menu.ItemIndicator>
                      <Check size={13} />
                    </Menu.ItemIndicator>
                  </span>
                  {t.themes[one]}
                </Menu.RadioItem>
              ))}
            </Menu.RadioGroup>
            <Menu.Separator />
            <Menu.Item onSelect={props.onGuide}>
              {t.guide} <kbd>F1</kbd>
            </Menu.Item>
            <Menu.Item onSelect={props.onAbout}>{t.about}</Menu.Item>
          </Menu.Content>
        </Menu.Portal>
      </Menu.Root>
    </header>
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
