import { Check } from "lucide-react";

interface Props {
  marked: boolean;
  onMark: () => void;
}

/**
 * Picks a dataset together with others. Only for the mouse: the row itself says whether it is
 * picked, and the space bar does the same.
 */
export function PickBox({ marked, onMark }: Props) {
  return (
    <span
      className={marked ? "pick marked" : "pick"}
      aria-hidden="true"
      onClick={(event) => {
        event.stopPropagation();
        onMark();
      }}
      onDoubleClick={(event) => event.stopPropagation()}
    >
      {marked && <Check size={12} strokeWidth={3} />}
    </span>
  );
}
