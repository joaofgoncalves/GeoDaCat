import declaration from "../../../aidecl.json";
import { en } from "../i18n/en";

const t = en.about.ai;
const { ai_usage: usage, declaration: made } = declaration;

/** What aidecl.json at the root of the repository says, so that both always agree. */
export function Declaration() {
  const share = usage.ai_proportion;
  const shares = [
    share.ai_generated_percent > 0 && t.made(share.ai_generated_percent),
    share.ai_assisted_percent > 0 && t.helped(share.ai_assisted_percent),
    share.human_only_percent > 0 && t.human(share.human_only_percent),
  ].filter(Boolean);
  return (
    <>
      <h3>{t.title}</h3>
      <p className="declared">{usage.summary}</p>
      <dl className="makers">
        <div>
          <dt>{t.share}</dt>
          <dd>
            {shares.join(", ")} {t.estimate}
          </dd>
        </div>
        <div>
          <dt>{t.tools}</dt>
          <dd>{usage.tools.map((tool) => `${tool.name} (${tool.model})`).join(", ")}</dd>
        </div>
        <div>
          <dt>{t.declared}</dt>
          <dd>{t.by(made.declared_by, made.date)}</dd>
        </div>
      </dl>
      <details className="declared">
        <summary>{t.more}</summary>
        <p>{made.notes}</p>
        <p>
          {t.file} {t.format}{" "}
          <a href="https://aidecl.org/" target="_blank" rel="noreferrer">
            aidecl.org
          </a>
          .
        </p>
      </details>
    </>
  );
}
