import { RotateCw } from "lucide-react";
import { Component, type ReactNode } from "react";
import { en } from "../i18n/en";

interface Props {
  /** What stands in the place of the part that failed. */
  otherwise: (reload: ReactNode) => ReactNode;
  children: ReactNode;
}

/** Keeps a fault in one part from emptying the whole window. Reloading brings everything back,
 *  because the search and the open map are in the address. */
export class Boundary extends Component<Props, { failed: boolean }> {
  override state = { failed: false };

  static getDerivedStateFromError() {
    return { failed: true };
  }

  override render() {
    if (!this.state.failed) return this.props.children;
    return this.props.otherwise(
      <button type="button" onClick={() => window.location.reload()}>
        <RotateCw size={14} /> {en.fault.reload}
      </button>,
    );
  }
}
