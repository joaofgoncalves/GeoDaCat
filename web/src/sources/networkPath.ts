/** Stands for the whole network where a path is expected. */
export const NETWORK = "\\\\";

export const isNetwork = (path: string) => path.startsWith(NETWORK);

/** `NAS` for `\\NAS\GIS\Maps`. */
export const computerOf = (path: string) => path.slice(NETWORK.length).split("\\")[0] ?? "";

/** Whether a path leads to a computer, and not yet to one of its folders. */
export const isComputer = (path: string) =>
  isNetwork(path) && path !== NETWORK && path.replace(/\\+$/, "") === NETWORK + computerOf(path);

/** What people type or paste into the field for a computer: `NAS`, `\\NAS\GIS`, `smb://nas/gis`. */
export function pathOfComputer(text: string): string {
  const parts = text
    .trim()
    .replace(/^"|"$/g, "")
    .replace(/^(smb|file|cifs):/i, "")
    .split(/[\\/]+/)
    .filter(Boolean);
  return parts.length > 0 ? NETWORK + parts.join("\\") : "";
}
