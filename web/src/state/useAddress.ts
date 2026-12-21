import { useEffect, useRef } from "react";
import { readAddress, readWorkspace, writeAddress, writeWorkspace } from "./address";
import { useAppState } from "./state";

/** Keeps the address of the page in step with the search, in both directions. */
export function useAddress() {
  const [state, dispatch] = useAppState();
  const written = writeWorkspace(state.workspace, state.map) ?? writeAddress(state);
  const typing = useRef(state.text);
  useEffect(() => {
    if (window.location.hash.replace(/^#/, "") === written) return;
    const address = written ? `#${written}` : window.location.pathname;
    // Each letter and each move of the map would fill the history with steps nobody wants back.
    const minor = typing.current !== state.text || state.follow;
    typing.current = state.text;
    if (minor) window.history.replaceState(null, "", address);
    else window.history.pushState(null, "", address);
  }, [written, state.text, state.follow]);
  useEffect(() => {
    const back = () => {
      dispatch({ do: "restore", search: readAddress(window.location.hash) });
      dispatch({ do: "workspace", ...readWorkspace(window.location.hash) });
    };
    window.addEventListener("popstate", back);
    return () => window.removeEventListener("popstate", back);
  }, [dispatch]);
}
