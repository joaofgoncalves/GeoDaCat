const SHOWN = 3;

/** The first tags of a dataset, small below its name. */
export function TagMarks({ tags }: { tags: string[] }) {
  if (tags.length === 0) return null;
  const more = tags.length - SHOWN;
  return (
    <span className="tag-marks" title={tags.join(", ")}>
      {tags.slice(0, SHOWN).map((tag) => (
        <span key={tag}>{tag}</span>
      ))}
      {more > 0 && <span>+{more}</span>}
    </span>
  );
}
