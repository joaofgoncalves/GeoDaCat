import { Power } from "lucide-react";
import { en } from "../i18n/en";
import { useChangeProgram, useProgram, useQuit } from "../system/program";

const t = en.settings.program;

/** Starting and ending, for desktops where no icon near the clock can be counted on. */
export function Program() {
  const { data } = useProgram();
  const change = useChangeProgram();
  const quit = useQuit();
  if (!data) return null;
  return (
    <>
      <label className="check">
        <input
          type="checkbox"
          checked={data.starts_at_sign_in ?? false}
          disabled={change.isPending}
          onChange={(event) => change.mutate({ starts_at_sign_in: event.target.checked })}
        />
        <span>
          {t.start}
          <small>{t.startHint}</small>
        </span>
      </label>
      <p className="quiet">{t.stays}</p>
      <button
        type="button"
        className="plain"
        disabled={quit.isPending}
        onClick={() => quit.mutate()}
      >
        <Power size={15} /> {en.quit.now}
      </button>
    </>
  );
}
