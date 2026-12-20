import { en } from "../i18n/en";

interface Props {
  name: string;
  marked: boolean;
  onMark: () => void;
}

/** Picks a dataset together with others. The keyboard does the same with the space bar. */
export function PickBox({ name, marked, onMark }: Props) {
  return (
    <input
      type="checkbox"
      className="pick"
      tabIndex={-1}
      aria-label={en.selection.pick(name)}
      checked={marked}
      onChange={onMark}
      onClick={(event) => event.stopPropagation()}
      onDoubleClick={(event) => event.stopPropagation()}
    />
  );
}
