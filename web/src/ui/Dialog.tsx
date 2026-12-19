import * as Radix from "@radix-ui/react-dialog";
import { X } from "lucide-react";
import type { ReactNode } from "react";
import { en } from "../i18n/en";

interface Props {
  title: string;
  open: boolean;
  onClose: () => void;
  wide?: boolean;
  full?: boolean;
  children: ReactNode;
}

export function Dialog({ title, open, onClose, wide, full, children }: Props) {
  return (
    <Radix.Root open={open} onOpenChange={(next) => !next && onClose()}>
      <Radix.Portal>
        <Radix.Overlay className="dialog-shade" />
        <Radix.Content
          className={full ? "dialog full" : wide ? "dialog wide" : "dialog"}
          aria-describedby={undefined}
          // Return to the page as it was, without a focus ring jumping to a menu that is gone.
          onCloseAutoFocus={(event) => event.preventDefault()}
        >
          <header>
            <Radix.Title>{title}</Radix.Title>
            <Radix.Close className="icon-button" aria-label={en.close}>
              <X size={16} />
            </Radix.Close>
          </header>
          {children}
        </Radix.Content>
      </Radix.Portal>
    </Radix.Root>
  );
}
