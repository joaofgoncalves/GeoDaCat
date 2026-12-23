import {
  Database,
  DatabaseBackup,
  Eraser,
  Gauge,
  type LucideIcon,
  Palette,
  Plug,
  Power,
  RefreshCw,
  Shapes,
  Wifi,
} from "lucide-react";
import { lazy, Suspense } from "react";
import { Backups } from "../backup/Backups";
import { en } from "../i18n/en";
import { useAccess } from "../network/access";
import { ConnectSteps } from "../network/ConnectSteps";
import { NetworkSettings } from "../network/NetworkSettings";
import { useProgram } from "../system/program";
import { Updates, useUpdates } from "../system/Updates";
import { Dialog } from "../ui/Dialog";
import { chosenTheme } from "../ui/theme";
import { Catalogue } from "./Catalogue";
import { Erasing } from "./Erasing";
import { Indexing } from "./Indexing";
import { closeSettings, openSettings, type SettingsPage, useSettings } from "./open";
import { Program } from "./Program";
import { Themes } from "./Themes";

const t = en.settings;
// It brings a part of the map library.
const BackgroundChoice = lazy(() =>
  import("../map/Basemaps").then((module) => ({ default: module.BackgroundChoice })),
);

const ICONS: Record<SettingsPage, LucideIcon> = {
  look: Palette,
  themes: Shapes,
  indexing: Gauge,
  catalogue: Database,
  backups: DatabaseBackup,
  network: Wifi,
  programs: Plug,
  updates: RefreshCw,
  program: Power,
  erasing: Eraser,
};

/** Everything that one sets once and then forgets, in one place. */
export function SettingsDialog() {
  const { isOpen, page } = useSettings();
  const { is_host } = useAccess();
  const canUpdate = useUpdates().data?.possible ?? false;
  const canStart = typeof useProgram().data?.starts_at_sign_in === "boolean";
  const forEverybody: SettingsPage[] = ["look", "themes", "programs"];
  const pages = (Object.keys(t.pages) as SettingsPage[]).filter(
    (one) =>
      (is_host || forEverybody.includes(one)) &&
      (one !== "updates" || canUpdate) &&
      (one !== "program" || canStart),
  );
  const shown = pages.includes(page) ? page : "look";
  if (!isOpen) return null;
  return (
    <Dialog title={t.title} open wide tall onClose={closeSettings}>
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
                onClick={() => openSettings(one)}
              >
                <Icon size={16} /> {t.pages[one]}
              </button>
            );
          })}
        </nav>
        <section aria-label={t.pages[shown]} className="preferences-page">
          {shown === "look" && <Look />}
          {shown === "themes" && <Themes />}
          {shown === "indexing" && <Indexing />}
          {shown === "catalogue" && <Catalogue />}
          {shown === "backups" && <Backups onRestored={closeSettings} />}
          {shown === "network" && <NetworkSettings />}
          {shown === "programs" && <ConnectSteps />}
          {shown === "updates" && <Updates />}
          {shown === "program" && <Program />}
          {shown === "erasing" && <Erasing onErased={closeSettings} />}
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
