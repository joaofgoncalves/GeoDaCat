import { useEffect } from "react";
import { useDark } from "../ui/theme";
import { type Colour, hex, over, read } from "./colours";

/**
 * GeoDaCat's own window around the page (docs/adr/0020). Browsers have none, and nothing outside
 * this folder and the style sheet may count on it.
 */
interface Host {
  postMessage(text: string): void;
  addEventListener(kind: "message", listener: (event: MessageEvent<string>) => void): void;
  removeEventListener(kind: "message", listener: (event: MessageEvent<string>) => void): void;
}

const host = (window as { chrome?: { webview?: Host } }).chrome?.webview;
export const hasOwnWindow = host !== undefined;

const ROW = 44; // height of the toolbar, or of its first row in a narrow window

function describe() {
  const bar = document.querySelector(".command-bar");
  if (!bar) return null;
  const style = getComputedStyle(bar);
  const shade = document.querySelector(".dialog-shade");
  const dim = shade && read(getComputedStyle(shade).backgroundColor);
  const seen = (text: string): string | null => {
    const colour: Colour | null = read(text);
    return colour && hex(dim ? over(dim, colour) : colour);
  };
  const back = seen(style.backgroundColor);
  const text = seen(style.color);
  if (!back || !text) return null;
  const height = Math.min(bar.getBoundingClientRect().height, ROW) - 1; // its line stays visible
  return {
    bar: { back, text, height: Math.round(height * window.devicePixelRatio) },
    ground: getComputedStyle(document.documentElement).getPropertyValue("--canvas").trim(),
  };
}

/** Tells the window how the page looks, and makes room for its buttons. Once, in the app. */
export function useOwnWindow() {
  const isDark = useDark();
  useEffect(() => {
    if (!host) return;
    const page = document.documentElement;
    page.dataset.window = "own";
    let room = 0;
    let said = "";
    const tell = () => {
      // Zooming changes the size of a pixel of the page, not that of the buttons.
      page.style.setProperty("--window-buttons", `${room / window.devicePixelRatio}px`);
      const text = JSON.stringify(describe());
      if (text !== "null" && text !== said) host.postMessage(text);
      said = text;
    };
    const heard = (event: MessageEvent<string>) => {
      room = Number(JSON.parse(event.data).buttons) || 0;
      tell();
    };
    const dialogs = new MutationObserver(tell); // they stand directly in the body
    dialogs.observe(document.body, { childList: true });
    host.addEventListener("message", heard);
    window.addEventListener("resize", tell);
    document.addEventListener("contextmenu", withoutBrowserMenu);
    host.postMessage(JSON.stringify({ hello: true }));
    tell();
    return () => {
      dialogs.disconnect();
      host.removeEventListener("message", heard);
      window.removeEventListener("resize", tell);
      document.removeEventListener("contextmenu", withoutBrowserMenu);
    };
  }, [isDark]);
}

/** "Back" and "Save as" belong to a browser. Where there is text to copy or paste, it stays. */
function withoutBrowserMenu(event: MouseEvent) {
  const target = event.target as Element | null;
  if (target?.closest("input, textarea, [contenteditable], a, img")) return;
  if (window.getSelection()?.toString()) return;
  event.preventDefault();
}
