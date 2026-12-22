import * as Menu from "@radix-ui/react-dropdown-menu";
import { Download, ImageDown, Layers, List, Scissors } from "lucide-react";
import { useState } from "react";
import type { Kind, Selection } from "../api/client";
import { en } from "../i18n/en";
import { useAccess } from "../network/access";
import { useAppState } from "../state/state";
import { DataDialog } from "./DataDialog";
import { ListDialog } from "./ListDialog";
import { saveList } from "./save";

const t = en.exportMenu;

interface Props {
  className: string;
  /** What is exported: all results, those that were picked, or one. */
  label: string;
  withText?: boolean;
  what: () => Selection;
  count: number;
  /** When it is only one. */
  name?: string;
  kind?: Kind;
  /** Opens the dialog for pictures, unless there is nothing to see. */
  onPictures?: () => void;
}

export function ExportMenu(props: Props) {
  const { className, label, withText, what, count, name, kind, onPictures } = props;
  const [open, setOpen] = useState<"list" | "data" | null>(null);
  const { is_host } = useAccess();
  const [, dispatch] = useAppState();
  const close = () => setOpen(null);
  const forQgis = () =>
    saveList(what(), "qlr").then(
      () => dispatch({ do: "notify", text: t.qgisSaved }),
      (error: Error) => dispatch({ do: "notify", text: error.message, bad: true }),
    );
  return (
    <>
      <Menu.Root>
        <Menu.Trigger className={className} aria-label={label} title={label}>
          <Download size={className === "tile" ? 18 : 15} /> {withText && <span>{t.title}</span>}
        </Menu.Trigger>
        <Menu.Portal>
          <Menu.Content className="menu" align="end" sideOffset={4}>
            {onPictures && (
              <Menu.Item onSelect={onPictures}>
                <ImageDown size={15} /> {t.pictures}
              </Menu.Item>
            )}
            {is_host && (
              <Menu.Item onSelect={() => setOpen("data")}>
                <Scissors size={15} /> {t.data}
              </Menu.Item>
            )}
            <Menu.Item onSelect={forQgis}>
              <Layers size={15} /> {t.qgis}
            </Menu.Item>
            <Menu.Item onSelect={() => setOpen("list")}>
              <List size={15} /> {t.list}
            </Menu.Item>
          </Menu.Content>
        </Menu.Portal>
      </Menu.Root>
      {open === "list" && <ListDialog what={what()} count={count} onClose={close} />}
      {open === "data" && (
        <DataDialog what={what()} count={count} name={name} kind={kind} onClose={close} />
      )}
    </>
  );
}
