import * as Popover from "@radix-ui/react-popover";
import { CircleQuestionMark, Info, TriangleAlert } from "lucide-react";
import { type PointerEvent, type ReactNode, useRef, useState } from "react";

const ICONS = { guess: CircleQuestionMark, doubt: TriangleAlert, fact: Info };
const LINGER = 180; // milliseconds, to move the mouse from the mark to its text

interface Props {
  /** What the mark is, for those who cannot see it. */
  label: string;
  tone?: keyof typeof ICONS;
  children: ReactNode;
}

/** A small mark that explains something: when the mouse is over it, or after a click, a tap or
 * Enter. Unlike a `title` it also works without a mouse, and may hold a button. */
export function Hint({ label, tone = "guess", children }: Props) {
  const [open, setOpen] = useState(false);
  const leaving = useRef<ReturnType<typeof setTimeout> | null>(null);
  const Icon = ICONS[tone];
  const stay = (event: PointerEvent) => {
    if (event.pointerType !== "mouse") return;
    if (leaving.current) clearTimeout(leaving.current);
    setOpen(true);
  };
  const leave = (event: PointerEvent) => {
    if (event.pointerType === "mouse") leaving.current = setTimeout(() => setOpen(false), LINGER);
  };
  return (
    <Popover.Root open={open} onOpenChange={setOpen}>
      <Popover.Trigger
        className={`hint ${tone}`}
        aria-label={label}
        onPointerEnter={stay}
        onPointerLeave={leave}
        onClick={(event) => {
          event.preventDefault(); // the mouse has opened it already; a click must not close it
          event.stopPropagation();
          setOpen(true);
        }}
      >
        <Icon size={13} />
      </Popover.Trigger>
      <Popover.Portal>
        <Popover.Content
          className="popover hint-text"
          aria-label={label}
          sideOffset={5}
          collisionPadding={8}
          onOpenAutoFocus={(event) => event.preventDefault()}
          onPointerEnter={stay}
          onPointerLeave={leave}
        >
          {children}
        </Popover.Content>
      </Popover.Portal>
    </Popover.Root>
  );
}
