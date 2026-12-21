import { ArrowDown, ArrowUp } from "lucide-react";
import { en } from "../../i18n/en";
import { editLegend, type Legend, type MapDocument } from "../document";
import { usePageLayout } from "../queries";
import { Amount, Choice } from "./Controls";

const t = en.composer.styles;

export function LegendSettings({
  doc,
  element,
  change,
}: {
  doc: MapDocument;
  element: Legend;
  change: (e: Legend) => void;
}) {
  const page = usePageLayout(doc);
  const items = page.data?.legends[element.id] ?? [];
  return (
    <>
      <Amount
        label={t.columns}
        value={element.columns}
        min={1}
        max={6}
        step={1}
        change={(columns) => change({ ...element, columns })}
      />
      <Choice
        label={t.vertical}
        value={element.vertical}
        change={(vertical) => change({ ...element, vertical })}
      />
      <details className="style-section" open>
        <summary>{t.entries}</summary>
        {!items.length && <p className="quiet">{t.noEntries}</p>}
        {items.map((item) => {
          const { key, layer, name } = item;
          const entry = element.entries.find((e) => e.key === key);
          const peers = items.filter((i) =>
            key === layer ? i.layer === i.key : i.layer === layer && i.key !== layer,
          );
          return (
            <div key={key} className={layer === key ? "style-row" : "style-row sub-entry"}>
              <input
                type="checkbox"
                aria-label={t.show(name)}
                checked={entry?.visible ?? true}
                onChange={(e) =>
                  change(editLegend(element, items, key, { visible: e.currentTarget.checked }))
                }
              />
              <input
                aria-label={t.rename(name)}
                maxLength={200}
                value={entry?.name ?? name}
                placeholder={name}
                onChange={(e) =>
                  change(editLegend(element, items, key, { name: e.currentTarget.value }))
                }
              />
              {[-1, 1].map((move) => (
                <button
                  type="button"
                  className="icon-button"
                  disabled={!peers[peers.indexOf(item) + move]}
                  aria-label={move < 0 ? en.composer.up(name) : en.composer.down(name)}
                  key={move}
                  onClick={() => change(editLegend(element, items, key, {}, move))}
                >
                  {move < 0 ? <ArrowUp size={14} /> : <ArrowDown size={14} />}
                </button>
              ))}
            </div>
          );
        })}
        <button
          type="button"
          disabled={!element.entries.length}
          onClick={() => change({ ...element, entries: [] })}
        >
          {t.reset}
        </button>
      </details>
    </>
  );
}
