import * as Radix from "@radix-ui/react-dialog";
import { X } from "lucide-react";
import { type ReactNode, useRef } from "react";
import { en } from "../i18n/en";

interface Props {
  title: string;
  open: boolean;
  onClose: () => void;
  wide?: boolean;
  full?: boolean;
  /** Keeps its height, whatever is in it. */
  tall?: boolean;
  children: ReactNode;
}

export function Dialog({ title, open, onClose, wide, full, tall, children }: Props) {
  const opener = useRef<Element | null>(null);
  return (
    <Radix.Root open={open} onOpenChange={(next) => !next && onClose()}>
      <Radix.Portal>
        <Radix.Overlay className="dialog-shade" />
        <Radix.Content
          className={`dialog${full ? " full" : wide ? " wide" : ""}${tall ? " tall" : ""}`}
          aria-describedby={undefined}
          onOpenAutoFocus={() => {
            opener.current = document.activeElement;
          }}
          // Back to the button that opened it, unless that was an item of a menu, which is gone,
          // or something else has taken the focus already.
          onCloseAutoFocus={(event) => {
            event.preventDefault();
            const free = document.activeElement === document.body;
            if (free && opener.current instanceof HTMLElement && opener.current.isConnected)
              opener.current.focus({ preventScroll: true });
          }}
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
