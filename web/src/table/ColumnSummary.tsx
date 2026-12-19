import * as Popover from "@radix-ui/react-popover";
import { Sigma } from "lucide-react";
import { useState } from "react";
import type { Column } from "../api/client";
import { useColumnSummary } from "../api/queries";
import { en, number } from "../i18n/en";
import { show } from "./show";

const t = en.table;

/** What is in a column: how full it is, its range, and its most frequent values. */
export function ColumnSummary(props: { uid: string; index: number; column: Column }) {
  const { uid, index, column } = props;
  const [open, setOpen] = useState(false);
  return (
    <Popover.Root open={open} onOpenChange={setOpen}>
      <Popover.Trigger
        className="icon-button"
        aria-label={t.summary(column.name)}
        title={t.summary(column.name)}
      >
        <Sigma size={13} />
      </Popover.Trigger>
      <Popover.Portal>
        <Popover.Content className="popover" align="start" sideOffset={2} collisionPadding={8}>
          <strong className="path">{column.alias ?? column.name}</strong>
          <Facts uid={uid} index={index} type={column.type} />
        </Popover.Content>
      </Popover.Portal>
    </Popover.Root>
  );
}

function Facts({ uid, index, type }: { uid: string; index: number; type: string }) {
  const { data, error } = useColumnSummary(uid, index, true);
  if (error) return <p className="bad">{error.message}</p>;
  if (!data) return <p className="quiet">{t.summing}</p>;
  const rows: [string, string | null][] = [
    [t.facts.type, type],
    [t.facts.rows, number(data.rows)],
    [t.facts.empty, data.empty ? number(data.empty) : null],
    [t.facts.distinct, data.distinct === null ? t.many : number(data.distinct)],
    [t.facts.low, data.low === null ? null : show(data.low)],
    [t.facts.high, data.high === null ? null : show(data.high)],
    [t.facts.mean, data.mean === null ? null : String(Number(data.mean.toPrecision(6)))],
  ];
  const most = data.top[0]?.count ?? 1;
  return (
    <>
      <dl className="facts">
        {rows.map(
          ([name, value]) =>
            value !== null && (
              <div key={name}>
                <dt>{name}</dt>
                <dd>{value}</dd>
              </div>
            ),
        )}
      </dl>
      {most > 1 && (
        <>
          <p className="quiet">{t.top}</p>
          <ul className="top-values">
            {data.top.map(({ value, count }) => (
              <li key={String(value)}>
                <span className="name" title={show(value)}>
                  {show(value)}
                </span>
                <span className="bar" style={{ inlineSize: `${(count / most) * 60}px` }} />
                <span className="count">{number(count)}</span>
              </li>
            ))}
          </ul>
        </>
      )}
      {data.partial && <p className="quiet">{t.partial}</p>}
    </>
  );
}
