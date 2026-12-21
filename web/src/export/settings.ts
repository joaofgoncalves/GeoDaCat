/** How pictures are exported. Remembered for the next time. */
export interface ExportSettings {
  format: "png" | "jpeg" | "webp" | "tiff";
  unit: "px" | "cm" | "in";
  /** Longer side, in the unit above. */
  size: number;
  dpi: number;
  quality: number;
  transparent: boolean;
  /** What stands around the map. */
  title: boolean;
  scaleBar: boolean;
  northArrow: boolean;
  coordinateSystem: boolean;
}

export const LARGEST = 6000; // pixels, as in the server
export const SMALLEST = 50;
const KEY = "geodacat.export";
const INCH = 2.54;

export const standard: ExportSettings = {
  format: "png",
  unit: "px",
  size: 1600,
  dpi: 300,
  quality: 90,
  transparent: false,
  title: false,
  scaleBar: false,
  northArrow: false,
  coordinateSystem: false,
};

export function remembered(): ExportSettings {
  try {
    return { ...standard, ...JSON.parse(localStorage.getItem(KEY) ?? "{}") };
  } catch {
    return standard;
  }
}

export const remember = (settings: ExportSettings) =>
  localStorage.setItem(KEY, JSON.stringify(settings));

const perInch = (unit: ExportSettings["unit"]) => (unit === "cm" ? INCH : 1);

/** The longer side in pixels. */
export function pixels({ unit, size, dpi }: ExportSettings): number {
  return Math.round(unit === "px" ? size : (size / perInch(unit)) * dpi);
}

/** The same picture size in another unit. */
export function convert(settings: ExportSettings, unit: ExportSettings["unit"]): ExportSettings {
  const count = pixels(settings);
  const size = unit === "px" ? count : (count / settings.dpi) * perInch(unit);
  return { ...settings, unit, size: Number(size.toFixed(unit === "px" ? 0 : 2)) };
}

export const isPossible = (settings: ExportSettings) => {
  const count = pixels(settings);
  return count >= SMALLEST && count <= LARGEST && settings.dpi >= 30 && settings.dpi <= 1200;
};

/** Both sides in pixels, for a picture with this relation of width to height. */
export function sides(settings: ExportSettings, aspect: number): [number, number] {
  const longer = pixels(settings);
  return aspect >= 1
    ? [longer, Math.max(1, Math.round(longer / aspect))]
    : [Math.max(1, Math.round(longer * aspect)), longer];
}

export const hasQuality = ({ format }: ExportSettings) => format === "jpeg" || format === "webp";
export const hasResolution = ({ format }: ExportSettings) => format !== "webp";
export const canBeTransparent = ({ format }: ExportSettings) => format !== "jpeg";

const DRAFT = 900; // pixels, sharp enough for the dialog

/** `title` is the text. It counts only while the title is switched on. */
export function exportUrl(uid: string, settings: ExportSettings, title = "", look = ""): string {
  const query = new URLSearchParams({
    size: String(pixels(settings)),
    format: settings.format,
    quality: String(settings.quality),
    dpi: String(settings.dpi),
    transparent: String(settings.transparent && canBeTransparent(settings)),
    title: settings.title ? title.trim() : "",
    scale_bar: String(settings.scaleBar),
    north_arrow: String(settings.northArrow),
    coordinate_system: String(settings.coordinateSystem),
  });
  if (look) query.set("look", look);
  return `/api/datasets/${uid}/image?${query}`;
}

/** The same picture at once and small, for the dialog. */
export function draftUrl(uid: string, settings: ExportSettings, title: string, look = ""): string {
  const transparent = settings.transparent && canBeTransparent(settings);
  const small = { ...settings, transparent, format: "png", unit: "px", size: DRAFT } as const;
  return `${exportUrl(uid, { ...small, dpi: 96 }, title, look)}&draft=true`;
}

const ENDINGS = { png: "png", jpeg: "jpg", webp: "webp", tiff: "tif" };

/** File names for a whole list. Equal names get a number, or one would replace the other. */
export function fileNames(names: string[], format: ExportSettings["format"]): string[] {
  const used = new Map<string, number>();
  return names.map((name) => {
    const clean = name.replaceAll(/[\\/:*?"<>|]/g, "_").slice(0, 120) || "dataset";
    const key = clean.toLowerCase();
    const times = (used.get(key) ?? 0) + 1;
    used.set(key, times);
    return `${clean}${times > 1 ? ` (${times})` : ""}.${ENDINGS[format]}`;
  });
}
