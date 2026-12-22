import { type FormEvent, useId, useState } from "react";
import type { Details, Edit, Selection } from "../api/client";
import { dated } from "../format";
import { en } from "../i18n/en";
import { DateField } from "../ui/DateField";
import { Dialog } from "../ui/Dialog";
import { useEdit, useTagsAmong, useTeach, useWordsOf } from "./queries";
import { TagInput } from "./TagInput";
import { adding, forgetting, NO_PLAN, removing, TagLines, type TagPlan } from "./TagLines";
import { filledIn, splitTags } from "./words";

const t = en.edit;
const KEEP = "keep";
const SCANNED = "scanned";
const OTHER = "other";
type TextField = "title" | "description" | "credit" | "licence" | "link";
const LINES: TextField[] = ["credit", "licence", "link"];

interface Props {
  what: Selection;
  count: number;
  /** With a single dataset, its values are shown. With several, empty fields change nothing. */
  dataset?: Details;
  onClose: () => void;
}

export function EditDialog({ what, count, dataset, onClose }: Props) {
  const id = useId();
  const own = dataset?.own;
  const [draft, setDraft] = useState<Partial<Edit>>({});
  const save = useEdit();
  const teach = useTeach();
  const [words, setWords] = useState<string[]>([]);
  const [tags, setTags] = useState(NO_PLAN);
  const [typedTags, setTypedTags] = useState("");
  // What was typed but not confirmed with Enter is meant too.
  const allTags = adding(tags, splitTags(typedTags));
  const change = (part: Partial<Edit>) => setDraft({ ...draft, ...part });
  const ownDate = draft.dated !== undefined ? draft.dated : own?.dated;
  const recognised = dataset?.scanned_dated ? dated(dataset.scanned_dated) : "";
  const textOf = (field: TextField) => draft[field] ?? own?.[field] ?? "";
  const submit = (event: FormEvent) => {
    event.preventDefault();
    save.mutate(
      { what, edit: dataset ? draft : filledIn(draft), tags: allTags },
      {
        onSuccess: () => {
          if (draft.theme && words.length > 0) teach.mutate({ words, theme: draft.theme });
          onClose();
        },
      },
    );
  };
  const isUntouched =
    Object.keys(dataset ? draft : filledIn(draft)).length === 0 &&
    allTags.add.length + allTags.remove.length === 0;
  const stated = (name: string) => dataset?.documents.flatMap((d) => d.content[name] ?? [])[0];
  const placeholders: Partial<Record<TextField, string>> = {
    title: dataset?.name,
    description: stated("abstract"),
    credit: stated("organisations"),
    licence: stated("licence"),
    link: "https://",
  };
  const line = (field: TextField) => (
    <div className="field" key={field}>
      <label htmlFor={`${id}-${field}`}>{t.fields[field]}</label>
      <input
        id={`${id}-${field}`}
        value={textOf(field)}
        type={field === "link" ? "url" : "text"}
        placeholder={dataset ? placeholders[field] : t.unchanged}
        // biome-ignore lint/a11y/noAutofocus: the first field of a dialog that was just opened
        autoFocus={field === "title"}
        onChange={(event) => change({ [field]: event.target.value })}
      />
    </div>
  );
  return (
    <Dialog title={dataset ? t.titleOne(dataset.name) : t.titleMany(count)} open onClose={onClose}>
      <form onSubmit={submit}>
        <p className="quiet">{dataset ? t.hintOne : t.hintMany}</p>
        {dataset && line("title")}
        {!dataset && (
          <TagsField what={what} count={count} plan={tags} onPlan={setTags} onText={setTypedTags} />
        )}
        <div className="field">
          <label htmlFor={`${id}-description`}>{t.fields.description}</label>
          <textarea
            id={`${id}-description`}
            rows={3}
            value={textOf("description")}
            placeholder={dataset ? placeholders.description : t.unchanged}
            onChange={(event) => change({ description: event.target.value })}
          />
        </div>
        <div className="two-columns">
          <ThemeField
            own={draft.theme !== undefined ? draft.theme : own?.theme}
            scanned={dataset ? (dataset.scanned_theme ?? null) : undefined}
            touched={draft.theme !== undefined}
            onChange={(theme) => change({ theme })}
          />
          <div className="field">
            <label htmlFor={`${id}-dated`}>{t.fields.dated}</label>
            <DateField
              id={`${id}-dated`}
              name={t.fields.dated}
              inForm
              value={ownDate || null}
              start={dataset?.scanned_dated?.split("/")[0]}
              placeholder={ownDate === "" ? t.noDate : dataset ? recognised : t.unchanged}
              onChange={(value) => change({ dated: value ?? (dataset ? null : undefined) })}
              onWhole={(value) => change({ dated: value })}
            />
            <small>
              <button
                type="button"
                className="text-button"
                onClick={() => {
                  const back = dataset ? null : undefined;
                  change({ dated: ownDate === "" ? back : "" });
                }}
              >
                {ownDate !== "" ? t.hasNoDate : dataset ? t.otherDate : t.unchanged}
              </button>
            </small>
          </div>
        </div>
        {draft.theme && <Teach what={what} chosen={words} onChange={setWords} />}
        {LINES.map(line)}
        <footer>
          <button type="button" className="plain" onClick={onClose}>
            {en.cancel}
          </button>
          <button type="submit" disabled={isUntouched || save.isPending}>
            {dataset ? en.options.save : t.saveMany(count)}
          </button>
        </footer>
      </form>
    </Dialog>
  );
}

interface TagsProps {
  what: Selection;
  count: number;
  plan: TagPlan;
  onPlan: (plan: TagPlan) => void;
  onText: (text: string) => void;
}

/** Tags to add, and those that the datasets have now. Nothing happens before the form is saved. */
function TagsField({ what, count, plan, onPlan, onText }: TagsProps) {
  const id = useId();
  const tags = useTagsAmong(what).data ?? [];
  const onAll = tags.filter((tag) => tag.datasets === count).map((tag) => tag.name);
  return (
    <fieldset className="field tags-field" aria-labelledby={id}>
      <span id={id}>{en.tags.title}</span>
      <TagInput
        has={[...onAll, ...plan.add]}
        onAdd={(names) => onPlan(adding(plan, names))}
        onText={onText}
      />
      <TagLines
        tags={tags}
        count={count}
        plan={plan}
        onGive={(name) => onPlan(adding(plan, [name]))}
        onTake={(name) => onPlan(removing(plan, name, true))}
        onForget={(name) => onPlan(forgetting(plan, name))}
      />
    </fieldset>
  );
}

interface ThemeProps {
  own: string | null | undefined;
  /** What was recognised; undefined when several datasets are edited. */
  scanned: string | null | undefined;
  touched: boolean;
  onChange: (theme: string | null | undefined) => void;
}

function ThemeField({ own, scanned, touched, onChange }: ThemeProps) {
  const id = useId();
  const [typing, setTyping] = useState(own ? !t.themes.includes(own) : false);
  const single = scanned !== undefined;
  const value = typing ? OTHER : own != null ? own : single || touched ? SCANNED : KEEP;
  return (
    <div className="field">
      <label htmlFor={id}>{t.fields.theme}</label>
      <select
        id={id}
        value={value}
        onChange={({ target }) => {
          setTyping(target.value === OTHER);
          if (target.value === KEEP) onChange(undefined);
          else if (target.value === SCANNED) onChange(null);
          else if (target.value !== OTHER) onChange(target.value);
        }}
      >
        {!single && <option value={KEEP}>{t.unchanged}</option>}
        <option value={SCANNED}>{t.recognised(scanned)}</option>
        <option value="">{t.noTheme}</option>
        {t.themes.map((theme) => (
          <option key={theme}>{theme}</option>
        ))}
        <option value={OTHER}>{t.ownTheme}</option>
      </select>
      {typing && (
        <input
          aria-label={t.ownTheme}
          value={own ?? ""}
          // biome-ignore lint/a11y/noAutofocus: appears when somebody wants to type in it
          autoFocus
          onChange={(event) => onChange(event.target.value)}
        />
      )}
    </div>
  );
}

interface TeachProps {
  what: Selection;
  chosen: string[];
  onChange: (words: string[]) => void;
}

/** After a theme was chosen: others like these can be recognised from now on. */
function Teach({ what, chosen, onChange }: TeachProps) {
  const found = useWordsOf(what, true).data;
  if (!found || found.length === 0) return null;
  return (
    <fieldset className="teach">
      <legend>{en.themes.teach}</legend>
      {found.map(({ word, everywhere }) => (
        <label key={word} className="check">
          <input
            type="checkbox"
            checked={chosen.includes(word)}
            onChange={(event) =>
              onChange(
                event.target.checked ? [...chosen, word] : chosen.filter((one) => one !== word),
              )
            }
          />
          {word} <span className="quiet">{en.themes.inAll(everywhere)}</span>
        </label>
      ))}
    </fieldset>
  );
}
