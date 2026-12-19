import type { Item } from "../api/client";
import { en } from "../i18n/en";

const t = en.results.states;

export function StateMark({ item }: { item: Item }) {
  const text = !item.online ? t.offline : item.state in t ? t[item.state as keyof typeof t] : null;
  return text && <span className="state-mark">{text}</span>;
}
