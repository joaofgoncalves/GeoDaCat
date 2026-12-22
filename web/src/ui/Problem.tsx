/** Says why something could not be loaded. Without it, an empty list would look like an answer. */
export function Problem({ error }: { error: Error | null }) {
  if (!error) return null;
  return (
    <p className="bad" role="alert">
      {error.message}
    </p>
  );
}
