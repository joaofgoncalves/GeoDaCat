import type { Source } from "../api/client";
import { useScans } from "../api/queries";
import { en, when } from "../i18n/en";
import { Dialog } from "../ui/Dialog";
import { Problem } from "../ui/Problem";
import { summary } from "./history";

const t = en.history;

export function HistoryDialog({ source, onClose }: { source: Source; onClose: () => void }) {
  const { data: runs, error } = useScans(source.id);
  return (
    <Dialog title={t.title(source.name)} open onClose={onClose} wide>
      <p className="quiet">{source.next_scan ? t.next(when(source.next_scan)) : t.noNext}</p>
      <Problem error={error} />
      <div className="history">
        <table>
          <thead>
            <tr>
              <th scope="col">{t.started}</th>
              <th scope="col">{t.found}</th>
              <th scope="col">{t.took}</th>
            </tr>
          </thead>
          <tbody>
            {runs?.map((run) => (
              <tr key={run.id}>
                <td>{when(run.started_at)}</td>
                <td>{summary(run)}</td>
                <td>{run.finished_at ? t.duration(run.started_at, run.finished_at) : ""}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </Dialog>
  );
}
