import { Marked } from "marked";
import { useMemo, useRef, useState } from "react";
import guide from "../../../docs/guide.md?raw";
import { en } from "../i18n/en";
import { Dialog } from "../ui/Dialog";

const t = en.help;

interface Chapter {
  title: string;
  text: string;
  html: string;
}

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
        {/* biome-ignore lint/a11y/noNoninteractiveTabindex: the text scrolls, also by keyboard */}
        <article ref={page} tabIndex={0}>
          {chapter && (
            <>
              <h3>{chapter.title}</h3>
              <div dangerouslySetInnerHTML={{ __html: chapter.html }} />
            </>
          )}
        </article>
      </div>
    </Dialog>
  );
}
