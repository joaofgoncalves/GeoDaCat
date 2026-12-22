# 20. A window of our own

**Status:** accepted, 2026-12-22. Changes the last sentence of [ADR 1](0001-local-server-with-web-interface.md); the web interface stays the only one.

`GeoDaCat.exe` shows the interface in its own window with WebView2, the web engine that Windows 11 brings. Before, it borrowed a window from Edge.

**Why:** Edge puts a title bar above our toolbar, with our icon a second time, and uses one picture for that bar and for the taskbar button. A pinned window started Edge without our server. In a window of our own, name, search and window buttons share one bar, and Windows knows the program by its own name and icon.

**Rules**

- **Edge stays as the way out.** When the runtime is missing or fails at the start, the launcher opens the Edge window as before, then the default browser. Nobody may be left without a window.
- **The page must work without the window,** because other computers use a browser. `web/src/window/` is the only place that knows of it.
- **Messages of the page change how the window looks, and nothing else.** They are accepted from our own address only. Whatever needs rights stays in the server, behind `api/security.py`.
- **Other addresses open in the browser of the user,** never in our window.
- **Interfaces of WebView2** are called by their place in Microsoft's published tables (`webview.go`). Places and identifiers were compared with `Microsoft.Web.WebView2.Core.dll`. Never guess one: a wrong place ends the process.

**Rejected**

- `jchv/go-webview2` and `wailsapp/go-webview2`: both end the process from inside when something fails, and neither knows links to other pages or the title bar. We need about 300 lines.
- Tauri or Electron: a second program language or 100 MB for the same result.
- Microsoft's `WebView2Loader.dll`: one more file with a licence of its own. It finds the runtime in the registry and calls one function, and so do we. Every program that is linked with Microsoft's static loader calls the same function, so it cannot change without breaking them.
