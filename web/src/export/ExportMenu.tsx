import * as Menu from "@radix-ui/react-dropdown-menu";
import { Download, ImageDown, List } from "lucide-react";
import { en } from "../i18n/en";

const t = en.exportMenu;

interface Props {
  className: string;
  /** What is exported: all results, or those that were picked. */
  label: string;
  withText?: boolean;
  onPictures: () => void;
  onList: () => void;
}

export function ExportMenu({ className, label, withText, onPictures, onList }: Props) {
  return (
    <Menu.Root>
      <Menu.Trigger className={className} aria-label={label} title={label}>
        <Download size={15} /> {withText && t.title}
      </Menu.Trigger>
      <Menu.Portal>
        <Menu.Content className="menu" align="end" sideOffset={4}>
          <Menu.Item onSelect={onPictures}>
            <ImageDown size={15} /> {t.pictures}
          </Menu.Item>
          <Menu.Item onSelect={onList}>
            <List size={15} /> {t.list}
          </Menu.Item>
        </Menu.Content>
      </Menu.Portal>
    </Menu.Root>
  );
}
