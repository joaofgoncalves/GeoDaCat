import * as Menu from "@radix-ui/react-dropdown-menu";
import {
  ChevronRight,
  CircleQuestionMark,
  Cloud,
  Database,
  Ellipsis,
  Folder as FolderIcon,
  HardDrive,
  Network,
  RefreshCw,
  TriangleAlert,
  Unplug,
} from "lucide-react";
import { createContext, Fragment, type ReactNode, useContext, useState } from "react";
import type { Folder, Source } from "../api/client";
import {
  useChangeSource,
  useFolders,
  useRevealSource,
  useScanSource,
  useSources,
} from "../api/queries";
import { en, number } from "../i18n/en";
import { useAccess, usePathOf } from "../network/access";
import { useAppState } from "../state/state";
import { copyText } from "../ui/copy";
import { HistoryDialog } from "./HistoryDialog";
import { arrange, joined, useListView } from "./listView";
import { HeldDialog, OptionsDialog, ProblemsDialog, RemoveDialog } from "./SourceDialogs";
import { ViewMenu } from "./ViewMenu";

const t = en.sources;

/** Which sources and folders are open. Kept here, so that another order does not close them. */
const Opened = createContext<[ReadonlySet<string>, (opened: ReadonlySet<string>) => void]>([
  new Set(),
  () => {},
]);

function useOpened(key: string): [boolean, () => void] {
  const [opened, setOpened] = useContext(Opened);
  const toggle = () => {
    const next = new Set(opened);
    if (!next.delete(key)) next.add(key);
    setOpened(next);
  };
  return [opened.has(key), toggle];
}

export function SourcesPanel() {
  const sources = useSources().data;
  const [state, dispatch] = useAppState();
  const scan = useScanSource();
  const { may_change } = useAccess();
  const view = useListView();
  const pathOf = usePathOf();
  const opened = useState<ReadonlySet<string>>(new Set());
  const total = sources?.reduce((sum, source) => sum + source.datasets, 0) ?? 0;
  return (
    <Opened value={opened}>
      <section className="sources" aria-labelledby="sources-title">
        <header>
          <h2 id="sources-title">{t.title}</h2>
          {sources && sources.length > 0 && (
            <span className="tools">
              <ViewMenu onCollapse={() => opened[1](new Set())} />
              {may_change && (
                <button
                  type="button"
                  className="icon-button"
                  aria-label={t.scanAll}
                  title={t.scanAll}
                  disabled={sources.every((source) => source.activity === "listing")}
                  onClick={() => {
                    for (const { id } of sources) scan.mutate({ id });
                  }}
                >
                  <RefreshCw size={14} />
                </button>
              )}
            </span>
          )}
        </header>
        {sources?.length === 0 && <p className="quiet pad">{t.empty}</p>}
        {sources && sources.length > 0 && (
          <ul className={view.paths ? "tree paths" : "tree"}>
            <li>
              <Row
                icon={<Database size={15} />}
                name={t.all}
                count={total}
                current={state.place === null}
                onSelect={() => dispatch({ do: "go", place: null })}
              />
            </li>
            {arrange(sources, view, pathOf).map(({ place, sources: members }) => (
              <Fragment key={place ?? ""}>
                {place && <li className="place">{place}</li>}
                {members.map((source) => (
                  <SourceNode key={source.id} source={source} />
                ))}
              </Fragment>
            ))}
          </ul>
        )}
      </section>
    </Opened>
  );
}

/** Lets a long path continue on the next line after a backslash, not inside a word. */
function breakable(text: string): ReactNode {
  const parts = text.split(/(?<=\\)(?!\\)/);
  if (parts.length < 2) return text;
  return parts.map((part, i) => [part, <wbr key={i} />]);
}

interface RowProps {
  icon: ReactNode;
  name: string;
  title?: string;
  count: number;
  current: boolean;
  onSelect: () => void;
  depth?: number;
  open?: boolean;
  onToggle?: () => void;
  children?: ReactNode;
}

function Row(props: RowProps) {
  const { icon, name, title, count, current, onSelect, depth = 0, open, onToggle } = props;
  return (
    <div className={current ? "row current" : "row"} style={{ paddingLeft: 4 + depth * 14 }}>
      {onToggle ? (
        <button
          type="button"
          className="twisty"
          aria-expanded={open}
          aria-label={t.expand(name)}
          onClick={onToggle}
        >
          <ChevronRight size={14} />
        </button>
      ) : (
        <span className="twisty" />
      )}
      <button
        type="button"
        className="row-name"
        aria-current={current ? "true" : undefined}
        title={title}
        onClick={onSelect}
        onDoubleClick={onToggle}
      >
        {icon}
        <span className="name">{breakable(name)}</span>
        <span className="count">{number(count)}</span>
      </button>
      {props.children}
    </div>
  );
}

type OpenDialog = "options" | "remove" | "problems" | "history" | "held" | null;

function SourceNode({ source }: { source: Source }) {
  const [state, dispatch] = useAppState();
  const [open, toggle] = useOpened(`source-${source.id}`);
  const [dialog, setDialog] = useState<OpenDialog>(null);
  const { paths } = useListView();
  const { may_change } = useAccess();
  const path = usePathOf()(source);
  const isShare = path.startsWith("\\\\");
  // Where files are only listed on purpose, that is nothing to worry about.
  const troubled = source.unreadable + source.missing + (source.list_only ? 0 : source.cloud_only);
  const unlisted = source.last_scan?.unlisted ?? 0;
  return (
    <li>
      <Row
        icon={isShare ? <Network size={15} /> : <HardDrive size={15} />}
        name={paths ? path : source.name}
        title={path}
        count={source.datasets}
        current={state.place?.source === source.id && state.place.folder === null}
        onSelect={() =>
          dispatch({
            do: "go",
            place: { source: source.id, folder: null, trail: [source.name] },
          })
        }
        open={open}
        onToggle={source.datasets > 0 ? toggle : undefined}
      >
        <SourceMenu source={source} onOpen={setDialog} />
      </Row>
      <Progress source={source} />
      {!source.online && (
        <p className="source-note">
          <Unplug size={13} /> {t.offline}
        </p>
      )}
      {source.held > 0 && may_change && source.activity === "idle" && (
        <button type="button" className="source-note link" onClick={() => setDialog("held")}>
          <CircleQuestionMark size={13} /> {t.held(source.held)}
        </button>
      )}
      {source.list_only && source.cloud_only > 0 && (
        <p className="source-note">
          <Cloud size={13} /> {t.listOnly}
        </p>
      )}
      {(troubled > 0 || (unlisted > 0 && source.online)) && (
        <button type="button" className="source-note link" onClick={() => setDialog("problems")}>
          <TriangleAlert size={13} />
          {troubled > 0 ? t.problems(troubled) : t.unlisted(unlisted)}
        </button>
      )}
      {open && <Folders source={source} parent={null} trail={[source.name]} depth={1} />}
      {dialog === "options" && <OptionsDialog source={source} onClose={() => setDialog(null)} />}
      {dialog === "history" && <HistoryDialog source={source} onClose={() => setDialog(null)} />}
      {dialog === "held" && <HeldDialog source={source} onClose={() => setDialog(null)} />}
      {dialog === "remove" && <RemoveDialog source={source} onClose={() => setDialog(null)} />}
      {dialog === "problems" && <ProblemsDialog source={source} onClose={() => setDialog(null)} />}
    </li>
  );
}

function Progress({ source }: { source: Source }) {
  const { activity, assets, to_read, to_draw, datasets } = source;
  if (activity === "idle") return null;
  const text = {
    listing: () => t.activity.listing,
    reading: () => t.activity.reading(assets - to_read, assets),
    drawing: () => t.activity.drawing(to_draw),
    paused: () => t.activity.paused(to_read + to_draw),
  }[activity]();
  const all = activity === "drawing" ? datasets : assets;
  const left = activity === "drawing" ? to_draw : to_read;
  const known = activity !== "listing" && all > 0;
  return (
    <div className="progress">
      <progress
        max={known ? all : undefined}
        value={known ? Math.max(0, all - left) : undefined}
        aria-label={text}
      />
      <span>{text}</span>
    </div>
  );
}

function SourceMenu({ source, onOpen }: { source: Source; onOpen: (dialog: OpenDialog) => void }) {
  const scan = useScanSource();
  const change = useChangeSource();
  const reveal = useRevealSource();
  const { is_host, may_change } = useAccess();
  const pathOf = usePathOf();
  const [, dispatch] = useAppState();
  const copy = async () => {
    await copyText(pathOf(source));
    dispatch({ do: "notify", text: en.details.copied });
  };
  return (
    <Menu.Root>
      <Menu.Trigger
        className="icon-button row-menu"
        aria-label={t.actions(source.name)}
        title={t.actions(source.name)}
      >
        <Ellipsis size={15} />
      </Menu.Trigger>
      <Menu.Portal>
        <Menu.Content className="menu" align="start">
          {is_host && (
            <Menu.Item onSelect={() => reveal.mutate({ id: source.id })}>{t.openFolder}</Menu.Item>
          )}
          <Menu.Item onSelect={copy}>{t.copyPath}</Menu.Item>
          <Menu.Separator />
          {may_change && (
            <>
              <Menu.Item onSelect={() => scan.mutate({ id: source.id })}>{t.scan}</Menu.Item>
              <Menu.Item onSelect={() => change.mutate({ id: source.id, paused: !source.paused })}>
                {source.paused ? t.resume : t.pause}
              </Menu.Item>
            </>
          )}
          <Menu.Item onSelect={() => onOpen("history")}>{t.history}</Menu.Item>
          {may_change && (
            <>
              <Menu.Item onSelect={() => onOpen("options")}>{t.options}</Menu.Item>
              <Menu.Separator />
              <Menu.Item onSelect={() => onOpen("remove")}>{t.remove}</Menu.Item>
            </>
          )}
        </Menu.Content>
      </Menu.Portal>
    </Menu.Root>
  );
}

interface FoldersProps {
  source: Source;
  parent: number | null;
  trail: string[];
  depth: number;
}

function Folders({ source, parent, trail, depth }: FoldersProps) {
  const folders = useFolders(source.id, parent).data;
  return (
    <ul>
      {folders?.map((folder) => (
        <FolderNode key={folder.id} folder={folder} source={source} trail={trail} depth={depth} />
      ))}
    </ul>
  );
}

function FolderNode(props: { folder: Folder; source: Source; trail: string[]; depth: number }) {
  const { folder, source, depth } = props;
  const [state, dispatch] = useAppState();
  const [open, toggle] = useOpened(`folder-${folder.id}`);
  const trail = [...props.trail, folder.name];
  const { paths } = useListView();
  const path = joined(usePathOf()(source), folder.path);
  return (
    <li>
      <Row
        icon={<FolderIcon size={15} />}
        name={paths ? path : folder.name}
        title={path}
        count={folder.datasets}
        current={state.place?.folder === folder.id}
        onSelect={() =>
          dispatch({ do: "go", place: { source: source.id, folder: folder.id, trail } })
        }
        depth={depth}
        open={open}
        onToggle={folder.has_children ? toggle : undefined}
      />
      {open && <Folders source={source} parent={folder.id} trail={trail} depth={depth + 1} />}
    </li>
  );
}
