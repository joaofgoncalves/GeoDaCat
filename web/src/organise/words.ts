import type { Edit, Step } from "../api/client";
import { en } from "../i18n/en";

const t = en.changes;

/** `roads, Lisboa; 2019` are three tags. */
export const splitTags = (text: string) =>
  text
    .split(/[,;\n]/)
    .map((part) => part.trim())
    .filter(Boolean);

/** Several datasets keep what they have where a field was left empty. That there is no theme or no
 *  date is chosen, so there an empty value is a decision. */
export function filledIn(draft: Partial<Edit>): Partial<Edit> {
  const kept = Object.entries(draft).filter(
    ([field, value]) =>
      value !== undefined &&
      (field === "theme" || field === "dated" || (value !== "" && value !== null)),
  );
  return Object.fromEntries(kept);
}

/** What saving the form about several datasets did. */
export function saySaved(isEdited: boolean, add: string[], remove: string[], count: number) {
  const isTagged = add.length + remove.length > 0;
  if (isEdited) return isTagged ? en.edit.savedWithTags(count) : en.edit.saved(count);
  return add.length > 0 ? en.tags.added(add, count) : en.tags.removed(remove, count);
}

interface Detail {
  words?: string[];
  theme?: string;
  count?: number;
  name?: string;
  old?: string;
  new?: string;
  add?: string[];
  remove?: string[];
  to?: string;
  project?: string | null;
}

export function sayStep({ what, detail }: Pick<Step, "what" | "detail">): string {
  const d = detail as Detail;
  const { count = 0, name = "" } = d;
  switch (what) {
    case "tags":
      return d.add?.length ? en.tags.added(d.add, count) : en.tags.removed(d.remove ?? [], count);
    case "tag-renamed":
      return t.tagRenamed(d.old ?? "", d.new ?? "");
    case "tag-removed":
      return en.tags.gone(name);
    case "edit":
      return saySaved(true, d.add ?? [], d.remove ?? [], count);
    case "set-aside":
      return en.aside.hidden(count);
    case "taken-back":
      return en.aside.shown(count);
    case "place":
      return en.place.placed(count);
    case "project-made":
      return en.projects.made(name);
    case "project-from-folders":
      return en.projects.madeFrom(name, count);
    case "project-changed":
      return en.projects.changed(name);
    case "project-removed":
      return en.projects.removed(name);
    case "project-add":
      return en.projects.added(name, count);
    case "project-take-out":
      return en.projects.tookOut(name, count);
    case "search-saved":
      return en.searches.saved(name);
    case "search-changed":
      return en.searches.changed(name);
    case "search-removed":
      return en.searches.removed(name);
    case "layout-saved":
      return en.composer.personal["layout-saved"](name);
    case "layout-removed":
      return en.composer.personal["layout-removed"](name);
    case "style-saved":
      return en.composer.personal["style-saved"](name);
    case "style-removed":
      return en.composer.personal["style-removed"](name);
    case "map-picture":
      return en.composer.addedLogo(name);
    case "map-made":
      return en.maps.made(name);
    case "map-copied":
      return en.maps.copied(name);
    case "map-renamed":
      return en.maps.renamed(d.old ?? "", d.new ?? "");
    case "map-removed":
      return count > 1 ? en.maps.removedSome(count) : en.maps.removed(name);
    case "map-moved":
      return count > 1
        ? en.maps.moved(count, d.project ?? null)
        : en.maps.movedOne(name, d.project ?? null);
    case "repair":
      return en.repair.done(count);
    case "theme-words":
      return en.themes.taught(d.words ?? [], d.theme ?? "");
    case "theme-word-gone":
      return en.themes.forgotten(d.words ?? []);
    case "source-moved":
      return en.repair.sourceMoved(name, d.to ?? "");
    default:
      return what;
  }
}

interface Reason {
  where: string;
  word: string;
}

/** `“meteo” in the name, “tmax” and “precip” among the attributes` */
export function reasons(because: Reason[]): string {
  const places = [...new Set(because.map((one) => one.where))];
  return places
    .map((place) => {
      const words = because.filter((one) => one.where === place).map((one) => `“${one.word}”`);
      return en.themes.where[place]?.(words.join(", ")) ?? words.join(", ");
    })
    .join("; ");
}
