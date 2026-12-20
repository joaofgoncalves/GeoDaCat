import { Database, Funnel, Map as MapIcon, Search, SquareStack } from "lucide-react";
import { useDataset } from "../api/queries";
import { shownName } from "../format";
import { en } from "../i18n/en";
import { useProjects, useSearches } from "../organise/queries";
import { filterCount, useAppState } from "../state/state";
import { KindIcon } from "../ui/KindIcon";
import { type Section, showSection } from "../ui/PanelSection";
import { useLayout } from "./layout";
import { OPEN, PaneButtons, titleOf } from "./PaneButtons";

const t = en.layout;

/** What is left of the panel at the left: one click leads to each of its sections. */
export function LeftRail() {
  const layout = useLayout();
  const [state] = useAppState();
  const hasSearches = (useSearches().data?.length ?? 0) > 0;
  const hasProjects = useProjects().data !== undefined;
  const filters = filterCount(state);
  const sections: { id: Section; title: string; icon: typeof Database; isThere: boolean }[] = [
    { id: "sources", title: en.sources.title, icon: Database, isThere: true },
    { id: "projects", title: en.projects.title, icon: SquareStack, isThere: hasProjects },
    { id: "searches", title: en.searches.title, icon: Search, isThere: hasSearches },
    { id: "filters", title: en.filters.title, icon: Funnel, isThere: true },
  ];
  return (
    <nav className="rail" aria-label={t.rail}>
      <PaneButtons pane="left" />
      {sections
        .filter((section) => section.isThere)
        .map(({ id, title, icon: Icon }) => (
          <button
            key={id}
            type="button"
            className="icon-button"
            aria-label={id === "filters" && filters > 0 ? t.active(title, filters) : title}
            title={title}
            onClick={() => {
              layout?.open("left");
              showSection(id);
            }}
          >
            <Icon size={16} />
            {id === "filters" && filters > 0 && <span className="badge">{filters}</span>}
          </button>
        ))}
    </nav>
  );
}

/** What is left of the details: the name of the dataset they would show. */
export function DetailsRail() {
  const layout = useLayout();
  const [{ selected }] = useAppState();
  const { data } = useDataset(selected);
  const dataset = selected && data?.uid === selected ? data : undefined;
  const Icon = OPEN.details;
  return (
    <button
      type="button"
      className="rail upright"
      data-pane="details"
      aria-expanded={false}
      aria-label={t.open.details}
      title={titleOf("details", true)}
      onClick={() => layout?.open("details")}
    >
      <Icon size={16} />
      {dataset && <KindIcon kind={dataset.kind} size={15} />}
      <span>{dataset ? shownName(dataset) : en.details.title}</span>
    </button>
  );
}

/** What is left of the map. */
export function MapBar() {
  const layout = useLayout();
  const Icon = OPEN.map;
  return (
    <button
      type="button"
      className="pane-bar"
      data-pane="map"
      aria-expanded={false}
      aria-label={t.open.map}
      title={t.open.map}
      onClick={() => layout?.open("map")}
    >
      <MapIcon size={14} /> {en.results.map}
      <span className="spacer" />
      <Icon size={16} />
    </button>
  );
}
