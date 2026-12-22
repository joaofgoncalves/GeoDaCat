import type { ReactNode } from "react";
import { useBasemaps } from "../online/queries";

interface Props {
  id: string;
  title: string;
  group: string;
  checked: boolean;
  onChoose: () => void;
}

/** One background to choose, with a small picture of how it looks. */
export function BasemapCard({ id, title, group, checked, onChoose }: Props) {
  return (
    <label className="basemap-card" title={title}>
      <input type="radio" name={group} value={id} checked={checked} onChange={onChoose} />
      <Sample id={id} />
      <span>{title}</span>
    </label>
  );
}

/** Where the Nile meets the sea: water, desert, fields and, at night, lights. */
const PLACE = { z: 5, x: 18, y: 13 };

function Sample({ id }: { id: string }) {
  const picture = useBasemaps()?.tiles.find((one) => one.id === id && id !== "relief");
  if (picture) {
    const address = picture.url
      .replace("{z}", String(PLACE.z))
      .replace("{x}", String(PLACE.x))
      .replace("{y}", String(PLACE.y));
    return <img src={address} alt="" loading="lazy" onError={(e) => e.currentTarget.remove()} />;
  }
  return (
    <svg viewBox="0 0 72 48" preserveAspectRatio="xMidYMid slice" aria-hidden="true">
      {DRAWN[id] ?? DRAWN.own}
    </svg>
  );
}

const land = "M0 0H72V48H46C40 38 30 40 25 30S8 24 0 27Z";
const roads = "M-2 12 24 9 44 20 74 14M44 20 52 50M24 9 20-2M44 20 60-2";

function drawn(sea: string, ground: string, line: string, more?: ReactNode) {
  return (
    <>
      <path d="M0 0H72V48H0Z" fill={sea} />
      <path d={land} fill={ground} />
      {more}
      <path d={roads} fill="none" stroke={line} strokeWidth="1.8" />
    </>
  );
}

const DRAWN: Record<string, ReactNode> = {
  none: (
    <>
      <path d="M0 0H72V48H0Z" fill="#ffffff" />
      <path d="M0 48 72 0" stroke="#c3ccd3" />
    </>
  ),
  quiet: drawn("#cfd6da", "#f2f3f0", "#ffffff"),
  grey: drawn("#cfd6da", "#f2f3f0", "#ffffff"),
  dark: drawn("#10161b", "#262f38", "#4a5865"),
  streets: drawn("#a5cfe6", "#f5f1e8", "#f2b84f", <path d="M50 24H72V44H56Z" fill="#cbe3bb" />),
  relief: (
    <>
      <path d="M0 0H72V48H0Z" fill="#e4e7e4" />
      <path d="M0 34 14 16 24 28 40 6 54 26 62 18 72 30V48H0Z" fill="#c3c9c7" />
      <path d="M40 6 54 26 62 18 72 30V48H50L44 30Z" fill="#98a19f" />
      <path d="M14 16 24 28 20 48H10L16 32Z" fill="#a8b0ae" />
    </>
  ),
  outline: (
    <>
      <path d="M0 0H72V48H0Z" fill="#dfe6eb" />
      <path d={land} fill="#f6f7f6" stroke="#aab5be" />
      <path d="M40-2 44 18 74 26" fill="none" stroke="#aab5be" />
    </>
  ),
  own: (
    <>
      <path d="M0 0H72V48H0Z" fill="#e1eff0" />
      <path d="M14 30 36 20 58 30 36 40Z" fill="#8fbfc4" />
      <path d="M14 22 36 12 58 22 36 32Z" fill="#0a6670" />
    </>
  ),
};
