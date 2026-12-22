import type { Item } from "../api/client";
import { previewUrl } from "../format";
import { KindIcon } from "../ui/KindIcon";

/** A small picture beside its name, so it needs no description of its own. Without `icon` it stays empty. */
export function Thumb({ item, icon }: { item: Item; icon?: number }) {
  return (
    <span className="thumb">
      {item.preview === "ready" ? (
        <img src={previewUrl(item)} alt="" loading="lazy" draggable={false} />
      ) : (
        icon && <KindIcon kind={item.kind} size={icon} />
      )}
    </span>
  );
}
