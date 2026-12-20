import { createContext, useContext } from "react";

/** Which branches of a tree are open. Kept above the tree, so another order does not close them. */
export const Opened = createContext<[ReadonlySet<string>, (opened: ReadonlySet<string>) => void]>([
  new Set(),
  () => {},
]);

export function useOpened(key: string): [boolean, () => void, () => void] {
  const [opened, setOpened] = useContext(Opened);
  const toggle = () => {
    const next = new Set(opened);
    if (!next.delete(key)) next.add(key);
    setOpened(next);
  };
  const open = () => setOpened(new Set(opened).add(key));
  return [opened.has(key), toggle, open];
}
