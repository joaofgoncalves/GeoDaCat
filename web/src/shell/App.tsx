import { X } from "lucide-react";
import { lazy, Suspense, useState } from "react";
import { Group, Panel, Separator, useDefaultLayout } from "react-resizable-panels";
import { useFreshResults, useSources } from "../api/queries";
import { DetailsPanel } from "../details/DetailsPanel";
import { FilterPanel } from "../filters/FilterPanel";
import { en } from "../i18n/en";
import { Results } from "../results/Results";
import { AddFolderDialog } from "../sources/AddFolderDialog";
import { SourcesPanel } from "../sources/SourcesPanel";
import { useAppState } from "../state/state";
import { useAddress } from "../state/useAddress";
import { SystemCheck } from "../system/SystemCheck";
import { Dialog } from "../ui/Dialog";
import { CommandBar } from "./CommandBar";
import { StatusBar } from "./StatusBar";
import { useNarrow } from "./useNarrow";

// The map library is larger than everything else together, so the rest appears first.
const SearchMap = lazy(() => import("../map/SearchMap"));

export function App() {
  const [dialog, setDialog] = useState<"add" | "system" | null>(null);
  const sources = useSources();
  const narrow = useNarrow();
  useFreshResults();
  useAddress();
  const add = () => setDialog("add");
  return (
    <div className="app">
      <CommandBar onAdd={add} onSystemCheck={() => setDialog("system")} />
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
      <StatusBar />
      <Notice />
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
  if (!state.map) return <Results />;
  return (
    <Group {...layout} orientation="vertical" className="columns">
      <Panel id="map" defaultSize="45" minSize={120}>
        <Suspense fallback={<div className="map" />}>
          <SearchMap />
        </Suspense>
      </Panel>
      <Separator className="divider flat" />
      <Panel id="results" minSize={160}>
        <Results />
      </Panel>
    </Group>
  );
}

function Stacked() {
  const [state] = useAppState();
  return (
    <div className="stacked">
      <Finder />
      <Results />
      {state.selected && <DetailsPanel />}
    </div>
  );
}

function Welcome({ onAdd }: { onAdd: () => void }) {
  return (
    <main className="welcome">
      <img src="/icon.svg" alt="" width={56} height={56} />
      <h2>{en.welcome.title}</h2>
      <p>{en.welcome.text}</p>
      <button type="button" onClick={onAdd}>
        {en.command.addFolder}
      </button>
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
