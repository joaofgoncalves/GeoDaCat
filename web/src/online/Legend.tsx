import { en } from "../i18n/en";

export const legendUrl = (uid: string, style: string) =>
  `/api/online/layers/${uid}/legend${style ? `?style=${encodeURIComponent(style)}` : ""}`;

/** The legend as the service has drawn it. Not every layer has one. */
export function Legend({
  uid,
  style,
  name,
  onNone,
}: {
  uid: string;
  style: string;
  name: string;
  onNone: () => void;
}) {
  return (
    <img
      className="web-legend"
      src={legendUrl(uid, style)}
      alt={en.webLayers.legend(name)}
      onError={onNone}
    />
  );
}
