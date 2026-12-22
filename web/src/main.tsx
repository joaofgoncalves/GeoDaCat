import "@fontsource/ibm-plex-sans/400.css";
import "@fontsource/ibm-plex-sans/500.css";
import "@fontsource/ibm-plex-sans/600.css";
import "./theme.css";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { en } from "./i18n/en";
import { App } from "./shell/App";
import { StateProvider } from "./state/state";
import { Boundary } from "./ui/Boundary";

// The server is on this computer or this network, so an internet connection does not matter.
const queries = new QueryClient({
  defaultOptions: { queries: { networkMode: "always", retry: 1, refetchOnWindowFocus: false } },
});

// A window that is borrowed from Edge has a bar right above the name in the toolbar, so it tells
// what the name means. Tabs, and the taskbar for our own window, need both.
const isBorrowed = window.matchMedia("(display-mode: standalone)").matches;
document.title = isBorrowed ? en.fullName : `${en.app} – ${en.fullName}`;

const root = document.getElementById("root");
if (root) {
  createRoot(root).render(
    <StrictMode>
      <QueryClientProvider client={queries}>
        <StateProvider>
          <Boundary
            otherwise={(reload) => (
              <main className="fault" role="alert">
                <p>{en.fault.all}</p>
                {reload}
              </main>
            )}
          >
            <App />
          </Boundary>
        </StateProvider>
      </QueryClientProvider>
    </StrictMode>,
  );
}
