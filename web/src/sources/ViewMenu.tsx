import * as Menu from "@radix-ui/react-dropdown-menu";
import { Check, SlidersHorizontal } from "lucide-react";
import { en } from "../i18n/en";
import { type ListView, setListView, useListView } from "./listView";

const t = en.sources.view;
const SORTS = ["name", "datasets", "scanned", "added"] as const;

const Mark = () => (
  <Menu.ItemIndicator className="mark">
    <Check size={13} />
  </Menu.ItemIndicator>
);

/** How the sources are listed. Stays open, so that several things can be tried. */
export function ViewMenu({ onCollapse }: { onCollapse: () => void }) {
  const view = useListView();
  const stay = (event: Event) => event.preventDefault();
  return (
    <Menu.Root>
      <Menu.Trigger className="icon-button" aria-label={t.title} title={t.title}>
        <SlidersHorizontal size={14} />
      </Menu.Trigger>
      <Menu.Portal>
        <Menu.Content className="menu marked" align="end">
          <Menu.Label>{t.show}</Menu.Label>
          <Menu.RadioGroup
            value={view.paths ? "paths" : "names"}
            onValueChange={(value) => setListView({ paths: value === "paths" })}
          >
            <Menu.RadioItem value="names" onSelect={stay}>
              <Mark /> {t.names}
            </Menu.RadioItem>
            <Menu.RadioItem value="paths" onSelect={stay}>
              <Mark /> {t.paths}
            </Menu.RadioItem>
          </Menu.RadioGroup>
          <Menu.Separator />
          <Menu.Label>{t.sort}</Menu.Label>
          <Menu.RadioGroup
            value={view.sort}
            onValueChange={(sort) => setListView({ sort: sort as ListView["sort"] })}
          >
            {SORTS.map((sort) => (
              <Menu.RadioItem key={sort} value={sort} onSelect={stay}>
                <Mark /> {t.sorts[sort]}
              </Menu.RadioItem>
            ))}
          </Menu.RadioGroup>
          <Menu.Separator />
          <Menu.CheckboxItem
            checked={view.byPlace}
            onCheckedChange={(byPlace) => setListView({ byPlace })}
            onSelect={stay}
          >
            <Mark /> {t.byPlace}
          </Menu.CheckboxItem>
          <Menu.Separator />
          <Menu.Item onSelect={onCollapse}>{t.collapse}</Menu.Item>
        </Menu.Content>
      </Menu.Portal>
    </Menu.Root>
  );
}
