import * as Popover from "@radix-ui/react-popover";
import { CalendarDays } from "lucide-react";
import { useEffect, useId, useRef, useState } from "react";
import { en } from "../i18n/en";
import { Calendar, type CalendarProps } from "./Calendar";
import { firstDay, isDay, lastDay, readDate, writeDate } from "./dates";

const t = en.calendar;

interface Props extends Omit<CalendarProps, "onPick"> {
  id?: string;
  /** For readers of the screen, where no label belongs to the field. */
  label?: string;
  /** What the button with the calendar is for. */
  name: string;
  placeholder?: string;
  /** Only whole dates, no months and years. */
  exact?: boolean;
  /** Part of a form: a date counts while it is typed, and a wrong one keeps it from being sent. */
  inForm?: boolean;
  /** null: the field was emptied. */
  onChange: (value: string | null) => void;
}

/** A date to type, day first, or to pick from a calendar. */
export function DateField(props: Props) {
  const { value, label, name, exact, inForm, placeholder, onChange, onWhole, ...calendar } = props;
  const own = useId();
  const id = props.id ?? own;
  const [text, setText] = useState(value ? writeDate(value) : "");
  const [wrong, setWrong] = useState<string | null>(null);
  const [open, setOpen] = useState(false);
  const input = useRef<HTMLInputElement>(null);
  const typed = useRef(text);
  typed.current = text;
  useEffect(() => {
    // Not while somebody types: "2005-03" may go on.
    if (readDate(typed.current) !== value) setText(value ? writeDate(value) : "");
    setWrong(null);
  }, [value]);
  const faultOf = (text: string) => {
    if (!text.trim()) return null;
    const read = readDate(text);
    if (read === null || (exact && !isDay(read))) return exact ? t.wrongDay : t.wrong;
    const { min, max } = calendar;
    const isOut = (min && lastDay(read) < min) || (max && firstDay(read) > max);
    return isOut ? t.outside(min && writeDate(min), max && writeDate(max)) : null;
  };
  const take = () => {
    if (value && text === writeDate(value)) return setWrong(null);
    const read = readDate(text);
    const fault = faultOf(text);
    setWrong(fault);
    if (fault) return;
    // As everybody else writes it. When this leads to another value, its text follows.
    setText(value ? writeDate(value) : "");
    if (read !== value) onChange(read);
  };
  const type = (next: string) => {
    setText(next);
    if (!inForm) return;
    const fault = faultOf(next);
    input.current?.setCustomValidity(fault ?? "");
    if (!fault && readDate(next) !== value) onChange(readDate(next));
  };
  const pick = (next: string) => {
    input.current?.setCustomValidity("");
    setOpen(false);
    onChange(next);
  };
  return (
    <>
      <div className="date-field">
        <input
          ref={input}
          id={id}
          value={text}
          aria-label={label}
          autoComplete="off"
          spellCheck={false}
          maxLength={24}
          placeholder={placeholder ?? t.example}
          aria-invalid={wrong !== null || undefined}
          aria-describedby={wrong ? `${id}-wrong` : undefined}
          onChange={(event) => type(event.target.value)}
          onBlur={take}
          onKeyDown={(event) => {
            if (event.key === "Enter") take();
          }}
        />
        <Popover.Root open={open} onOpenChange={setOpen}>
          <Popover.Trigger asChild>
            <button type="button" className="icon-button" aria-label={t.open(name)} title={t.title}>
              <CalendarDays size={14} />
            </button>
          </Popover.Trigger>
          <Popover.Portal>
            <Popover.Content
              className="popover with-calendar"
              align="end"
              sideOffset={4}
              collisionPadding={8}
              aria-label={t.open(name)}
              onOpenAutoFocus={(event) => event.preventDefault()}
            >
              <Calendar
                {...calendar}
                value={value}
                onPick={pick}
                onWhole={
                  onWhole &&
                  ((span) => {
                    setOpen(false);
                    input.current?.setCustomValidity("");
                    onWhole(span);
                  })
                }
              />
            </Popover.Content>
          </Popover.Portal>
        </Popover.Root>
      </div>
      {wrong && (
        <small id={`${id}-wrong`} className="bad" role="alert">
          {wrong}
        </small>
      )}
    </>
  );
}
