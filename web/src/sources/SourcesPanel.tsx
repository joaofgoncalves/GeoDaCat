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
import { type ReactNode, useState } from "react";
import type { Folder, Source } from "../api/client";
import { useChangeSource, useFolders, useScanSource, useSources } from "../api/queries";
import { en, number } from "../i18n/en";
import { useAppState } from "../state/state";
import { HistoryDialog } from "./HistoryDialog";
import { HeldDialog, OptionsDialog, ProblemsDialog, RemoveDialog } from "./SourceDialogs";

const t = en.sources;

export function SourcesPanel() {
  const sources = useSources().data;
  const [state, dispatch] = useAppState();
  const scan = useScanSource();
  const total = sources?.reduce((sum, source) => sum + source.datasets, 0) ?? 0;
  return (
    <section className="sources" aria-labelledby="sources-title">
      <header>
        <h2 id="sources-title">{t.title}</h2>
        {sources && sources.length > 0 && (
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
      </header>
      {sources?.length === 0 && <p className="quiet pad">{t.empty}</p>}
      {sources && sources.length > 0 && (
        <ul className="tree">
          <li>
            <Row
              icon={<Database size={15} />}
              name={t.all}
              count={total}
              current={state.place === null}
              onSelect={() => dispatch({ do: "go", place: null })}
            />
          </li>
          {sources.map((source) => (
            <SourceNode key={source.id} source={source} />
          ))}
        </ul>
      )}
    </section>
  );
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
        <span className="name">{name}</span>
        <span className="count">{number(count)}</span>
      </button>
      {props.children}
    </div>
  );
}

type Opened = "options" | "remove" | "problems" | "history" | "held" | null;

function SourceNode({ source }: { source: Source }) {
  const [state, dispatch] = useAppState();
  const [open, setOpen] = useState(false);
  const [dialog, setDialog] = useState<Opened>(null);
  const isShare = source.path.startsWith("\\\\");
  // Where files are only listed on purpose, that is nothing to worry about.
  const troubled = source.unreadable + source.missing + (source.list_only ? 0 : source.cloud_only);
  const unlisted = source.last_scan?.unlisted ?? 0;
  return (
    <li>
      <Row
        icon={isShare ? <Network size={15} /> : <HardDrive size={15} />}
        name={source.name}
        title={source.path}
        count={source.datasets}
        current={state.place?.source === source.id && state.place.folder === null}
        onSelect={() =>
          dispatch({
            do: "go",
            place: { source: source.id, folder: null, trail: [source.name] },
          })
        }
        open={open}
        onToggle={source.datasets > 0 ? () => setOpen(!open) : undefined}
      >
        <SourceMenu source={source} onOpen={setDialog} />
      </Row>
      <Progress source={source} />
      {!source.online && (
        <p className="source-note">
          <Unplug size={13} /> {t.offline}
        </p>
      )}
      {source.held > 0 && source.activity === "idle" && (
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

function SourceMenu({ source, onOpen }: { source: Source; onOpen: (dialog: Opened) => void }) {
  const scan = useScanSource();
  const change = useChangeSource();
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
          <Menu.Item onSelect={() => scan.mutate({ id: source.id })}>{t.scan}</Menu.Item>
          <Menu.Item onSelect={() => change.mutate({ id: source.id, paused: !source.paused })}>
            {source.paused ? t.resume : t.pause}
          </Menu.Item>
          <Menu.Item onSelect={() => onOpen("history")}>{t.history}</Menu.Item>
          <Menu.Item onSelect={() => onOpen("options")}>{t.options}</Menu.Item>
          <Menu.Separator />
          <Menu.Item onSelect={() => onOpen("remove")}>{t.remove}</Menu.Item>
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
  const [open, setOpen] = useState(false);
  const trail = [...props.trail, folder.name];
  return (
    <li>
      <Row
        icon={<FolderIcon size={15} />}
        name={folder.name}
        count={folder.datasets}
        current={state.place?.folder === folder.id}
        onSelect={() =>
          dispatch({ do: "go", place: { source: source.id, folder: folder.id, trail } })
        }
        depth={depth}
        open={open}
        onToggle={folder.has_children ? () => setOpen(!open) : undefined}
      />
      {open && <Folders source={source} parent={folder.id} trail={trail} depth={depth + 1} />}
    </li>
  );
}
