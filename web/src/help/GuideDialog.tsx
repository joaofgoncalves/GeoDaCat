import { Marked } from "marked";
import { type MouseEvent, useEffect, useMemo, useRef, useState } from "react";
import guide from "../../../docs/guide.md?raw";
import { en } from "../i18n/en";
import { Dialog } from "../ui/Dialog";

const t = en.help;

interface Chapter {
  title: string;
  text: string;
  html: string;
}

/** The name of a heading in a link, as GitHub makes it. */
const slug = (heading: string) =>
  heading
    .toLowerCase()
    .replace(/[^\p{L}\p{N}\s-]/gu, "")
    .trim()
    .replace(/\s/g, "-");

/** The user guide, which is also a page of the repository. Its text is ours, so it is safe. */
function chapters(): Chapter[] {
  const marked = new Marked({ gfm: true });
  return guide
    .split(/^## /m)
    .slice(1)
    .map((part) => {
      const [title = "", ...rest] = part.split("\n");
      const text = rest.join("\n");
      return { title, text: `${title}\n${text}`.toLowerCase(), html: marked.parse(text) as string };
    });
}

export default function GuideDialog({ onClose }: { onClose: () => void }) {
  const all = useMemo(chapters, []);
  const [words, setWords] = useState("");
  const [open, setOpen] = useState(0);
  const page = useRef<HTMLElement>(null);
  const wanted = words.toLowerCase().split(/\s+/).filter(Boolean);
  const found = all.filter((one) => wanted.every((word) => one.text.includes(word)));
  const chapter = found.find((one) => one === all[open]) ?? found[0];

  // Links lead to other places in the guide. In the window, an address would open a map.
  const [target, setTarget] = useState<string | null>(null);
  const follow = (event: MouseEvent<HTMLElement>) => {
    const link = event.target instanceof Element ? event.target.closest("a") : null;
    const name = link?.getAttribute("href")?.match(/^#(.+)$/)?.[1];
    if (!name) return;
    event.preventDefault();
    const to = all.findIndex((one) =>
      [one.title, ...(one.html.match(/(?<=<h3>).*?(?=<\/h3>)/g) ?? [])].some(
        (heading) => slug(heading) === name,
      ),
    );
    if (to < 0) return;
    setWords("");
    setOpen(to);
    setTarget(name);
  };
  useEffect(() => {
    if (!target) return;
    const headings = [...(page.current?.querySelectorAll("h3") ?? [])];
    headings.find((one) => slug(one.textContent) === target)?.scrollIntoView();
    page.current?.focus({ preventScroll: true });
    setTarget(null);
  }, [target]);
  return (
    <Dialog title={t.title} open onClose={onClose} wide>
      <div className="guide">
        <nav aria-label={t.chapters}>
          <input
            type="search"
            placeholder={t.search}
            aria-label={t.search}
            value={words}
            onChange={(event) => setWords(event.target.value)}
          />
          <ul>
            {found.map((one) => (
              <li key={one.title}>
                <button
                  type="button"
                  aria-current={one === chapter ? "page" : undefined}
                  onClick={() => {
                    setOpen(all.indexOf(one));
                    page.current?.scrollTo(0, 0);
                  }}
                >
                  {one.title}
                </button>
              </li>
            ))}
          </ul>
          {found.length === 0 && <p className="quiet">{t.nothing}</p>}
        </nav>
        {/* biome-ignore-start lint/a11y/noNoninteractiveTabindex: the text scrolls, also by keyboard */}
        {/* biome-ignore-start lint/a11y/useKeyWithClickEvents: Enter on a link is a click too */}
        <article ref={page} tabIndex={0} onClick={follow}>
          {chapter && (
            <>
              <h3>{chapter.title}</h3>
              <div dangerouslySetInnerHTML={{ __html: chapter.html }} />
            </>
          )}
        </article>
        {/* biome-ignore-end lint/a11y/useKeyWithClickEvents: only here */}
        {/* biome-ignore-end lint/a11y/noNoninteractiveTabindex: only here */}
      </div>
    </Dialog>
  );
}
