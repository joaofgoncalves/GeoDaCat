import { useId } from "react";
import type { SourceOptions } from "../api/client";
import { en } from "../i18n/en";

const t = en.options;

/** Text as typed. Turned into patterns only when saved. */
export interface OptionsDraft {
  include: string;
  exclude: string;
  depth: string;
}

export const emptyDraft: OptionsDraft = { include: "", exclude: "", depth: "" };

export const toDraft = (options: SourceOptions): OptionsDraft => ({
  include: (options.include ?? []).join("\n"),
  exclude: (options.exclude ?? []).join("\n"),
  depth: options.max_depth?.toString() ?? "",
});

export const fromDraft = (draft: OptionsDraft): SourceOptions => ({
  include: lines(draft.include),
  exclude: lines(draft.exclude),
  max_depth: draft.depth.trim() === "" ? null : Number(draft.depth),
});

const lines = (text: string) =>
  text
    .split("\n")
    .map((line) => line.trim())
    .filter(Boolean);

interface Props {
  draft: OptionsDraft;
  onChange: (draft: OptionsDraft) => void;
}

export function OptionsFields({ draft, onChange }: Props) {
  const id = useId();
  return (
    <>
      <div className="two-columns">
        <div className="field">
          <label htmlFor={`${id}-in`}>{t.include}</label>
          <textarea
            id={`${id}-in`}
            rows={3}
            spellCheck={false}
            value={draft.include}
            aria-describedby={`${id}-in-hint`}
            onChange={(e) => onChange({ ...draft, include: e.target.value })}
          />
          <small id={`${id}-in-hint`}>{t.includeHint}</small>
        </div>
        <div className="field">
          <label htmlFor={`${id}-out`}>{t.exclude}</label>
          <textarea
            id={`${id}-out`}
            rows={3}
            spellCheck={false}
            value={draft.exclude}
            aria-describedby={`${id}-out-hint`}
            onChange={(e) => onChange({ ...draft, exclude: e.target.value })}
          />
          <small id={`${id}-out-hint`}>{t.excludeHint}</small>
        </div>
      </div>
      <div className="field narrow">
        <label htmlFor={`${id}-depth`}>{t.depth}</label>
        <input
          id={`${id}-depth`}
          type="number"
          min={0}
          max={100}
          value={draft.depth}
          aria-describedby={`${id}-depth-hint`}
          onChange={(e) => onChange({ ...draft, depth: e.target.value })}
        />
        <small id={`${id}-depth-hint`}>{t.depthHint}</small>
      </div>
    </>
  );
}

export function ListOnly(props: { checked: boolean; onChange: (checked: boolean) => void }) {
  return (
    <label className="check">
      <input
        type="checkbox"
        checked={props.checked}
        onChange={(event) => props.onChange(event.target.checked)}
      />
      <span>
        {en.listOnly.label}
        <small>{en.listOnly.hint}</small>
      </span>
    </label>
  );
}
