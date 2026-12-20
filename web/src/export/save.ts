import { explain, type Selection } from "../api/client";

/** Hands a file to the browser, which saves it like any download. */
export function save(data: Blob, name: string) {
  const link = document.createElement("a");
  link.href = URL.createObjectURL(data);
  link.download = name;
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 60_000);
}

/** Fetches a list of datasets and saves it. Throws with the server's explanation. */
export async function saveList(what: Selection, format: string) {
  const answer = await fetch("/api/lists", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ what, format }),
  });
  if (!answer.ok) throw new Error(explain(await answer.json().catch(() => null)));
  const name = /filename="(.+?)"/.exec(answer.headers.get("content-disposition") ?? "")?.[1];
  save(await answer.blob(), name ?? `datasets.${format}`);
}
