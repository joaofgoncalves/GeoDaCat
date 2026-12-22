import { Table2, X } from "lucide-react";
import { lazy, type ReactNode, Suspense, useEffect, useState } from "react";
import { Group, Panel, Separator, useDefaultLayout } from "react-resizable-panels";
import { useFreshResults, useSources } from "../api/queries";
import { BackupsDialog } from "../backup/BackupsDialog";
import { DetailsPanel } from "../details/DetailsPanel";
import { FilterPanel } from "../filters/FilterPanel";
import { en } from "../i18n/en";
import { useAccess } from "../network/access";
import { ClientDialog } from "../network/ClientDialog";
import { ConnectDialog } from "../network/ConnectDialog";
import { NetworkDialog } from "../network/NetworkDialog";
import { AddServiceDialog } from "../online/AddServiceDialog";
import { ServicesPanel } from "../online/ServicesPanel";
import { ChangesDialog } from "../organise/ChangesDialog";
import { ProjectsPanel } from "../organise/ProjectsPanel";
import { useUndo } from "../organise/queries";
import { SavedSearches } from "../organise/SavedSearches";
import { Results } from "../results/Results";
import { AddDatabaseDialog } from "../sources/AddDatabaseDialog";
import { AddFolderDialog } from "../sources/AddFolderDialog";
import { SourcesPanel } from "../sources/SourcesPanel";
import { useAppState } from "../state/state";
import { useAddress } from "../state/useAddress";
import { AboutDialog } from "../system/AboutDialog";
import { Rescue } from "../system/Rescue";
import { AttributeTable } from "../table/AttributeTable";
import { Boundary } from "../ui/Boundary";
import { Dialog } from "../ui/Dialog";
import { useTheme } from "../ui/theme";
import { useOwnWindow } from "../window/own";
import { CommandBar } from "./CommandBar";
import { BAR, LayoutProvider, RAIL, useLayout } from "./layout";
import { PaneButtons } from "./PaneButtons";
import { DetailsRail, LeftRail, MapBar } from "./Rails";
import { StatusBar } from "./StatusBar";
import { useNarrow } from "./useNarrow";

// The map library is larger than everything else together, so the rest appears first.
const SearchMap = lazy(() => import("../map/SearchMap"));
const GuideDialog = lazy(() => import("../help/GuideDialog"));
// Only for those who make maps.
const Composer = lazy(() => import("../composer/Composer"));

export function App() {
  const [dialog, setDialog] = useState<
    "add" | "database" | "service" | "about" | "network" | "backups" | "changes" | "connect" | null
  >(null);
  // On its own, so that F1 leaves a dialog open that somebody is filling in.
  const [isGuideOpen, setGuideOpen] = useState(false);
  const sources = useSources();
  const narrow = useNarrow();
  const [{ workspace }] = useAppState();
  useTheme();
  useOwnWindow();
  useFreshResults();
  useAddress();
  const add = () => setDialog("add");
  useEffect(() => {
    const help = (event: KeyboardEvent) => {
      if (event.key !== "F1") return;
      event.preventDefault();
      setGuideOpen(true);
    };
    window.addEventListener("keydown", help);
    return () => window.removeEventListener("keydown", help);
  }, []);
  return (
    <div className="app">
      <CommandBar
        onAdd={add}
        onDatabase={() => setDialog("database")}
        onService={() => setDialog("service")}
        onNetwork={() => setDialog("network")}
        onBackups={() => setDialog("backups")}
        onChanges={() => setDialog("changes")}
        onConnect={() => setDialog("connect")}
        onGuide={() => setGuideOpen(true)}
        onAbout={() => setDialog("about")}
      />
      {workspace === "maps" ? (
        <Boundary otherwise={(reload) => <Fault as="main" reload={reload} text={en.fault.maps} />}>
          <Suspense fallback={<main className="composer" />}>
            <Composer />
          </Suspense>
        </Boundary>
      ) : sources.data === undefined ? (
        <main className="welcome">
          {sources.error && (
            <p className="bad" role="alert">
              {sources.error.message}
            </p>
          )}
          {sources.error && <Rescue />}
        </main>
      ) : sources.data.length === 0 ? (
        <Welcome onAdd={add} onService={() => setDialog("service")} />
      ) : narrow ? (
        <Stacked />
      ) : (
        <SideBySide />
      )}
      <StatusBar onNetwork={() => setDialog("network")} onAbout={() => setDialog("about")} />
      <Notice />
      {dialog === "network" && <NetworkDialog onClose={() => setDialog(null)} />}
      {dialog === "database" && <AddDatabaseDialog onClose={() => setDialog(null)} />}
      {dialog === "service" && <AddServiceDialog onClose={() => setDialog(null)} />}
      {dialog === "backups" && <BackupsDialog onClose={() => setDialog(null)} />}
      {dialog === "changes" && <ChangesDialog onClose={() => setDialog(null)} />}
      {dialog === "connect" && <ConnectDialog onClose={() => setDialog(null)} />}
      <ClientDialog />
      <AddFolderDialog open={dialog === "add"} onClose={() => setDialog(null)} />
      {dialog === "about" && <AboutDialog onClose={() => setDialog(null)} />}
      {isGuideOpen && (
        <Boundary
          otherwise={(reload) => (
            <Dialog title={en.help.title} open onClose={() => setGuideOpen(false)}>
              <Fault as="div" reload={reload} text={en.fault.guide} />
            </Dialog>
          )}
        >
          <Suspense>
            <GuideDialog onClose={() => setGuideOpen(false)} />
          </Suspense>
        </Boundary>
      )}
    </div>
  );
}

function Fault({ as: Tag, text, reload }: { as: "main" | "div"; text: string; reload: ReactNode }) {
  return (
    <Tag className="fault" role="alert">
      <p>{text}</p>
      {reload}
    </Tag>
  );
}

function SideBySide() {
  return (
    <LayoutProvider>
      <main className="frame">
        <Columns />
      </main>
    </LayoutProvider>
  );
}

function Columns() {
  const saved = useDefaultLayout({ id: "geodacat.columns", storage: localStorage });
  const layout = useLayout();
  if (!layout) return null;
  const { closed, panel } = layout;
  // What is closed stays in place unseen, so that it comes back as it was.
  return (
    <Group {...saved} className="columns">
      <Panel
        id="sources"
        defaultSize={270}
        minSize={200}
        maxSize="35"
        collapsedSize={RAIL}
        groupResizeBehavior="preserve-pixel-size"
        {...panel("left")}
      >
        <div className="side">
          <div className="side-content" hidden={closed.left}>
            <Finder />
            <PaneButtons pane="left" />
          </div>
          {closed.left && <LeftRail />}
        </div>
      </Panel>
      <Separator className="divider" />
      <Panel id="workspace" minSize={360}>
        <Workspace />
      </Panel>
      <Separator className="divider" />
      <Panel
        id="details"
        defaultSize={340}
        minSize={260}
        maxSize="45"
        collapsedSize={RAIL}
        groupResizeBehavior="preserve-pixel-size"
        {...panel("details")}
      >
        <div className="side">
          <div className="side-content" hidden={closed.details}>
            <DetailsPanel />
          </div>
          {closed.details && <DetailsRail />}
        </div>
      </Panel>
    </Group>
  );
}

function Finder() {
  return (
    <div className="panel finder">
      <SourcesPanel />
      <ServicesPanel />
      <ProjectsPanel />
      <SavedSearches />
      <FilterPanel />
    </div>
  );
}

function Workspace() {
  const saved = useDefaultLayout({ id: "geodacat.workspace", storage: localStorage });
  const layout = useLayout();
  const isClosed = layout?.closed.map ?? false;
  const [isNeeded, setNeeded] = useState(!isClosed);
  if (!isClosed && !isNeeded) setNeeded(true); // a map that nobody opens is never loaded
  if (!layout) return null;
  return (
    <Group {...saved} orientation="vertical" className="columns">
      <Panel
        id="map"
        defaultSize="45"
        minSize={120}
        collapsedSize={BAR.map}
        {...layout.panel("map")}
      >
        {isClosed && <MapBar />}
        <div className="map-frame" inert={isClosed}>
          {isNeeded && (
            <Boundary
              otherwise={(reload) => <Fault as="div" reload={reload} text={en.fault.map} />}
            >
              <Suspense fallback={<div className="map" />}>
                <SearchMap isShown={!isClosed} />
              </Suspense>
            </Boundary>
          )}
        </div>
      </Panel>
      <Separator className="divider flat" />
      <Panel id="results" minSize={160} collapsedSize={BAR.list} {...layout.panel("list")}>
        <LowerPane />
      </Panel>
    </Group>
  );
}

/** The results, and the attribute table of a dataset when one is open. */
function LowerPane() {
  const [{ table, pane }, dispatch] = useAppState();
  const isClosed = useLayout()?.closed.list ?? false;
  if (!table) return <Results isClosed={isClosed} />;
  return (
    <div className={isClosed ? "lower-pane closed" : "lower-pane"}>
      <div className="tabs">
        {/* Only tabs may be in a list of tabs, and one of ours has a button to close it. */}
        <span role="tablist" aria-label={en.table.tabs} aria-owns="tab-results tab-table" />
        <button
          type="button"
          role="tab"
          id="tab-results"
          aria-selected={pane === "results"}
          onClick={() => dispatch({ do: "pane", pane: "results" })}
        >
          {en.table.results}
        </button>
        <span className="closable">
          <button
            type="button"
            role="tab"
            id="tab-table"
            aria-selected={pane === "table"}
            onClick={() => dispatch({ do: "pane", pane: "table" })}
          >
            <Table2 size={14} /> <span className="name">{table.name}</span>
          </button>
          <button
            type="button"
            className="icon-button"
            aria-label={en.table.close(table.name)}
            title={en.table.close(table.name)}
            onClick={() => dispatch({ do: "closeTable" })}
          >
            <X size={13} />
          </button>
        </span>
        <span className="spacer" />
        <PaneButtons pane="list" />
      </div>
      {pane === "results" ? (
        <Results isClosed={isClosed} />
      ) : (
        <AttributeTable key={table.uid} uid={table.uid} />
      )}
    </div>
  );
}

function Stacked() {
  const [state] = useAppState();
  return (
    <main className="stacked">
      <Finder />
      <LowerPane />
      {state.selected && <DetailsPanel />}
    </main>
  );
}

function Welcome({ onAdd, onService }: { onAdd: () => void; onService: () => void }) {
  const { is_host, may_change, computer } = useAccess();
  if (!computer) return <main className="welcome" />; // not known yet who is asking
  return (
    <main className="welcome">
      <img src="/icon.svg" alt="" width={56} height={56} />
      <h2>{may_change ? en.welcome.title : en.welcome.guestTitle}</h2>
      <p>{may_change ? en.welcome.text : en.welcome.guestText}</p>
      {may_change && (
        <button type="button" onClick={onAdd}>
          {en.command.addFolder}
        </button>
      )}
      {is_host && (
        <button type="button" className="text-button" onClick={onService}>
          {en.welcome.service}
        </button>
      )}
    </main>
  );
}

function Notice() {
  const [{ notice }, dispatch] = useAppState();
  const undo = useUndo();
  if (!notice) return null;
  const { undo: step } = notice;
  return (
    <div
      key={`${notice.text}-${step}`}
      className={`toast${notice.bad ? " bad" : ""}${step ? " undoable" : ""}`}
      role={notice.bad ? "alert" : "status"}
      // Good news leaves by itself; problems stay until they are read.
      onAnimationEnd={() => !notice.bad && dispatch({ do: "dismiss" })}
    >
      {notice.text}
      {step && (
        <button type="button" className="text-button" onClick={() => undo.mutate(step)}>
          {en.changes.undo}
        </button>
      )}
      <button
        type="button"
        className="icon-button"
        aria-label={en.close}
        onClick={() => dispatch({ do: "dismiss" })}
      >
        <X size={14} />
      </button>
    </div>
  );
}
