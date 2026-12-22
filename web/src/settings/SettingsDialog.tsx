import {
  DatabaseBackup,
  Gauge,
  type LucideIcon,
  Palette,
  Plug,
  RefreshCw,
  Wifi,
} from "lucide-react";
import { lazy, Suspense } from "react";
import { Backups } from "../backup/Backups";
import { en } from "../i18n/en";
import { useAccess } from "../network/access";
import { ConnectSteps } from "../network/ConnectSteps";
import { NetworkSettings } from "../network/NetworkSettings";
import { Updates, useUpdates } from "../system/Updates";
import { Dialog } from "../ui/Dialog";
import { chosenTheme } from "../ui/theme";
import { Indexing } from "./Indexing";

const t = en.settings;
// It brings a part of the map library.
const BackgroundChoice = lazy(() =>
  import("../map/Basemaps").then((module) => ({ default: module.BackgroundChoice })),
);

export type SettingsPage = keyof typeof t.pages;
const ICONS: Record<SettingsPage, LucideIcon> = {
  look: Palette,
  indexing: Gauge,
  backups: DatabaseBackup,
  network: Wifi,
  programs: Plug,
  updates: RefreshCw,
};

interface Props {
  page: SettingsPage;
  onPage: (page: SettingsPage) => void;
  onClose: () => void;
}

/** Everything that one sets once and then forgets, in one place. */
export function SettingsDialog({ page, onPage, onClose }: Props) {
  const { is_host } = useAccess();
  const canUpdate = useUpdates().data?.possible ?? false;
  const forEverybody: SettingsPage[] = ["look", "programs"];
  const pages = (Object.keys(t.pages) as SettingsPage[]).filter(
    (one) => (is_host || forEverybody.includes(one)) && (one !== "updates" || canUpdate),
  );
  const shown = pages.includes(page) ? page : "look";
  return (
    <Dialog title={t.title} open wide tall onClose={onClose}>
      <div className="preferences">
        <nav aria-label={t.parts}>
          {pages.map((one) => {
            const Icon = ICONS[one];
            return (
              <button
                key={one}
                type="button"
                className="nav-item"
                aria-current={one === shown ? "page" : undefined}
                onClick={() => onPage(one)}
              >
                <Icon size={16} /> {t.pages[one]}
              </button>
            );
          })}
        </nav>
        <section aria-label={t.pages[shown]} className="preferences-page">
          {shown === "look" && <Look />}
          {shown === "indexing" && <Indexing />}
          {shown === "backups" && <Backups onRestored={onClose} />}
          {shown === "network" && <NetworkSettings />}
          {shown === "programs" && <ConnectSteps />}
          {shown === "updates" && <Updates />}
        </section>
      </div>
    </Dialog>
  );
}

function Look() {
  const theme = chosenTheme.use();
  return (
    <>
      <fieldset className="theme-cards">
        <legend>{t.theme}</legend>
        {(["light", "dark", "system"] as const).map((one) => (
          <label key={one}>
            <input
              type="radio"
              name="theme"
              className="hidden"
              checked={theme === one}
              onChange={() => chosenTheme.set(one)}
            />
            <span className={`theme-picture ${one}`} aria-hidden="true">
              <i />
              <i />
            </span>
            {t.themes[one]}
          </label>
        ))}
      </fieldset>
      <Suspense>
        <BackgroundChoice title={t.background} />
      </Suspense>
    </>
  );
}
