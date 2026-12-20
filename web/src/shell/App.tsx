import { Table2, X } from "lucide-react";
import { lazy, Suspense, useState } from "react";
import { Group, Panel, Separator, useDefaultLayout } from "react-resizable-panels";
import { useFreshResults, useSources } from "../api/queries";
import { DetailsPanel } from "../details/DetailsPanel";
import { FilterPanel } from "../filters/FilterPanel";
import { en } from "../i18n/en";
import { useAccess } from "../network/access";
import { ClientDialog } from "../network/ClientDialog";
import { NetworkDialog } from "../network/NetworkDialog";
import { Results } from "../results/Results";
import { AddFolderDialog } from "../sources/AddFolderDialog";
import { SourcesPanel } from "../sources/SourcesPanel";
import { useAppState } from "../state/state";
import { useAddress } from "../state/useAddress";
import { SystemCheck } from "../system/SystemCheck";
import { AttributeTable } from "../table/AttributeTable";
import { Dialog } from "../ui/Dialog";
import { CommandBar } from "./CommandBar";
import { StatusBar } from "./StatusBar";
import { useNarrow } from "./useNarrow";

// The map library is larger than everything else together, so the rest appears first.
const SearchMap = lazy(() => import("../map/SearchMap"));

export function App() {
  const [dialog, setDialog] = useState<"add" | "system" | "network" | null>(null);
  const sources = useSources();
  const narrow = useNarrow();
  useFreshResults();
  useAddress();
  const add = () => setDialog("add");
  return (
    <div className="app">
      <CommandBar
        onAdd={add}
        onNetwork={() => setDialog("network")}
        onSystemCheck={() => setDialog("system")}
      />
      {sources.data === undefined ? (
        <main className="welcome">
          {sources.error && (
            <p className="bad" role="alert">
              {sources.error.message}
            </p>
          )}
        </main>
      ) : sources.data.length === 0 ? (
        <Welcome onAdd={add} />
      ) : narrow ? (
        <Stacked />
      ) : (
        <SideBySide />
      )}
      <StatusBar onNetwork={() => setDialog("network")} />
      <Notice />
      {dialog === "network" && <NetworkDialog onClose={() => setDialog(null)} />}
      <ClientDialog />
      <AddFolderDialog open={dialog === "add"} onClose={() => setDialog(null)} />
      <Dialog title={en.system.title} open={dialog === "system"} onClose={() => setDialog(null)}>
        <SystemCheck />
      </Dialog>
    </div>
  );
}

function SideBySide() {
  const layout = useDefaultLayout({ id: "geodacat.columns", storage: localStorage });
  return (
    <Group {...layout} className="columns">
      <Panel id="sources" defaultSize={270} minSize={200} maxSize="35">
        <Finder />
      </Panel>
      <Separator className="divider" />
      <Panel id="workspace" minSize={360}>
        <Workspace />
      </Panel>
      <Separator className="divider" />
      <Panel id="details" defaultSize={340} minSize={260} maxSize="45">
        <DetailsPanel />
      </Panel>
    </Group>
  );
}

function Finder() {
  return (
    <div className="panel finder">
      <SourcesPanel />
      <FilterPanel />
    </div>
  );
}

function Workspace() {
  const [state] = useAppState();
  const layout = useDefaultLayout({ id: "geodacat.workspace", storage: localStorage });
  if (!state.map) return <LowerPane />;
  return (
    <Group {...layout} orientation="vertical" className="columns">
      <Panel id="map" defaultSize="45" minSize={120}>
        <Suspense fallback={<div className="map" />}>
          <SearchMap />
        </Suspense>
      </Panel>
      <Separator className="divider flat" />
      <Panel id="results" minSize={160}>
        <LowerPane />
      </Panel>
    </Group>
  );
}

/** The results, and the attribute table of a dataset when one is open. */
function LowerPane() {
  const [{ table, pane }, dispatch] = useAppState();
  if (!table) return <Results />;
  return (
    <div className="lower-pane">
      <div className="tabs" role="tablist" aria-label={en.table.tabs}>
        <button
          type="button"
          role="tab"
          aria-selected={pane === "results"}
          onClick={() => dispatch({ do: "pane", pane: "results" })}
        >
          {en.table.results}
        </button>
        <span className="closable">
          <button
            type="button"
            role="tab"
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
      </div>
      {pane === "results" ? <Results /> : <AttributeTable key={table.uid} uid={table.uid} />}
    </div>
  );
}

function Stacked() {
  const [state] = useAppState();
  return (
    <div className="stacked">
      <Finder />
      <LowerPane />
      {state.selected && <DetailsPanel />}
    </div>
  );
}

function Welcome({ onAdd }: { onAdd: () => void }) {
  const { may_change, computer } = useAccess();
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
    </main>
  );
}

function Notice() {
  const [{ notice }, dispatch] = useAppState();
  if (!notice) return null;
  return (
    <div
      key={notice.text}
      className={notice.bad ? "toast bad" : "toast"}
      role={notice.bad ? "alert" : "status"}
      // Good news leaves by itself; problems stay until they are read.
      onAnimationEnd={() => !notice.bad && dispatch({ do: "dismiss" })}
    >
      {notice.text}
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
