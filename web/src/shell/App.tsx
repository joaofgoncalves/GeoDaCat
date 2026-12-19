import { en } from "../i18n/en";
import { SystemCheck } from "../system/SystemCheck";
import { StatusBar } from "./StatusBar";

export function App() {
  return (
    <div className="app">
      <header className="command-bar">
        <img src="/icon.svg" alt="" width={20} height={20} />
        <h1>{en.app}</h1>
      </header>
      <aside className="panel sources" aria-labelledby="sources-title">
        <h2 id="sources-title">{en.sources.title}</h2>
        <p>{en.sources.empty}</p>
        <p className="quiet">{en.sources.next}</p>
      </aside>
      <main className="workspace">
        <SystemCheck />
      </main>
      <aside className="panel details" aria-labelledby="details-title">
        <h2 id="details-title">{en.details.title}</h2>
        <p className="quiet">{en.details.empty}</p>
      </aside>
      <StatusBar />
    </div>
  );
}
