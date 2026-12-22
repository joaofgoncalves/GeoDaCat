import * as Menu from "@radix-ui/react-dropdown-menu";
import {
  CircleQuestionMark,
  Cloud,
  Database,
  Ellipsis,
  Folder as FolderIcon,
  HardDrive,
  Network,
  RefreshCw,
  Server,
  TriangleAlert,
  Unplug,
} from "lucide-react";
import { Fragment, useState } from "react";
import type { Folder, Source } from "../api/client";
import {
  useChangeSource,
  useFolders,
  useRevealSource,
  useScanSource,
  useSources,
} from "../api/queries";
import { en } from "../i18n/en";
import { useAccess, usePathOf } from "../network/access";
import { FromFoldersDialog } from "../organise/ProjectDialogs";
import { MoveSourceDialog } from "../repair/MoveSourceDialog";
import { useAppState } from "../state/state";
import { copyText } from "../ui/copy";
import { PanelSection } from "../ui/PanelSection";
import { TreeRow } from "../ui/TreeRow";
import { Opened, useOpened } from "../ui/useOpened";
import { AddDatabaseDialog } from "./AddDatabaseDialog";
import { HistoryDialog } from "./HistoryDialog";
import { arrange, joined, useListView } from "./listView";
import { HeldDialog, OptionsDialog, ProblemsDialog, RemoveDialog } from "./SourceDialogs";
import { ViewMenu } from "./ViewMenu";

const t = en.sources;

export function SourcesPanel() {
  const everything = useSources().data;
  const sources = everything?.filter((source) => !source.service);
  const [state, dispatch] = useAppState();
  const scan = useScanSource();
  const { may_change } = useAccess();
  const view = useListView();
  const pathOf = usePathOf();
  const opened = useState<ReadonlySet<string>>(new Set());
  const total = everything?.reduce((sum, source) => sum + source.datasets, 0) ?? 0;
  return (
    <Opened value={opened}>
      <PanelSection
        id="sources"
        title={t.title}
        tools={
          sources &&
          sources.length > 0 && (
            <>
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
            </>
          )
        }
      >
        {everything && everything.length > 0 && (
          <ul className={view.paths ? "tree paths" : "tree"}>
            <li>
              <TreeRow
                icon={<Database size={15} />}
                name={t.all}
                count={total}
                current={state.place === null}
                onSelect={() => dispatch({ do: "go", place: null })}
              />
            </li>
            {arrange(sources ?? [], view, pathOf).map(({ place, sources: members }) => (
              <Fragment key={place ?? ""}>
                {place && <li className="place">{place}</li>}
                {members.map((source) => (
                  <SourceNode key={source.id} source={source} />
                ))}
              </Fragment>
            ))}
          </ul>
        )}
      </PanelSection>
    </Opened>
  );
}

type OpenDialog =
  "options" | "remove" | "problems" | "history" | "held" | "moved" | "password" | "projects" | null;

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
      <TreeRow
        icon={
          source.is_database ? (
            <Server size={15} />
          ) : isShare ? (
            <Network size={15} />
          ) : (
            <HardDrive size={15} />
          )
        }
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
      </TreeRow>
      <Progress source={source} />
      {!source.online && (
        <p className="source-note">
          <Unplug size={13} /> {t.offline}
          {may_change && !source.is_database && (
            <button type="button" className="text-button" onClick={() => setDialog("moved")}>
              {t.moved}
            </button>
          )}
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
      {dialog === "password" && (
        <AddDatabaseDialog source={source} onClose={() => setDialog(null)} />
      )}
      {dialog === "moved" && <MoveSourceDialog source={source} onClose={() => setDialog(null)} />}
      {dialog === "projects" && (
        <FromFoldersDialog
          source={source.id}
          folder={null}
          name={source.name}
          onClose={() => setDialog(null)}
        />
      )}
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
          {is_host && !source.is_database && (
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
              {!source.is_database && (
                <Menu.Item onSelect={() => onOpen("moved")}>{t.movedMenu}</Menu.Item>
              )}
              {source.is_database && is_host && (
                <Menu.Item onSelect={() => onOpen("password")}>{t.password}</Menu.Item>
              )}
              <Menu.Item onSelect={() => onOpen("projects")}>{t.makeProjects}</Menu.Item>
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
      <TreeRow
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
      >
        <FolderMenu folder={folder} source={source} path={path} />
      </TreeRow>
      {open && <Folders source={source} parent={folder.id} trail={trail} depth={depth + 1} />}
    </li>
  );
}

function FolderMenu({ folder, source, path }: { folder: Folder; source: Source; path: string }) {
  const reveal = useRevealSource();
  const { is_host, may_change } = useAccess();
  const [, dispatch] = useAppState();
  const [making, setMaking] = useState(false);
  const copy = async () => {
    await copyText(path);
    dispatch({ do: "notify", text: en.details.copied });
  };
  return (
    <>
      <Menu.Root>
        <Menu.Trigger
          className="icon-button row-menu"
          aria-label={t.actions(folder.name)}
          title={t.actions(folder.name)}
        >
          <Ellipsis size={15} />
        </Menu.Trigger>
        <Menu.Portal>
          <Menu.Content className="menu" align="start">
            {is_host && !source.is_database && (
              <Menu.Item onSelect={() => reveal.mutate({ id: source.id, folder: folder.id })}>
                {t.openFolder}
              </Menu.Item>
            )}
            <Menu.Item onSelect={copy}>{t.copyPath}</Menu.Item>
            {may_change && folder.datasets > 0 && (
              <Menu.Item onSelect={() => setMaking(true)}>{t.makeProjects}</Menu.Item>
            )}
          </Menu.Content>
        </Menu.Portal>
      </Menu.Root>
      {making && (
        <FromFoldersDialog
          source={source.id}
          folder={folder.id}
          name={folder.name}
          onClose={() => setMaking(false)}
        />
      )}
    </>
  );
}
