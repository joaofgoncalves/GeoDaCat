import * as Popover from "@radix-ui/react-popover";
import { Map as MapIcon, X } from "lucide-react";
import { useId } from "react";
import { en } from "../i18n/en";
import { ownBackgrounds } from "../online/shown";
import { BasemapCard } from "./BasemapCard";
import { BASEMAPS, type Background, chosenBackground, withNames } from "./basemap";

const t = en.basemaps;

/** Chooses what lies under the data on the map of the catalogue. */
export function Basemaps() {
  const group = useId();
  const chosen = chosenBackground.use();
  const names = withNames.use();
  const own = ownBackgrounds.use();
  const choose = (id: Background) => () => chosenBackground.set(id);
  const drop = (uid: string) => {
    ownBackgrounds.set(own.filter((one) => one.uid !== uid));
    if (chosen === `layer:${uid}`) chosenBackground.set("quiet");
  };
  return (
    <Popover.Root>
      <Popover.Trigger className="icon-button" aria-label={t.title} title={t.title}>
        <MapIcon size={15} />
      </Popover.Trigger>
      <Popover.Portal>
        <Popover.Content
          className="popover basemaps"
          side="right"
          align="end"
          sideOffset={8}
          collisionPadding={8}
          aria-label={t.title}
        >
          <fieldset className="basemap-cards">
            <legend>{t.title}</legend>
            {BASEMAPS.map((id) => (
              <BasemapCard
                key={id}
                id={id}
                title={t.names[id]}
                group={group}
                checked={chosen === id}
                onChoose={choose(id)}
              />
            ))}
          </fieldset>
          {own.length > 0 && (
            <fieldset className="own-basemaps">
              <legend>{t.own}</legend>
              {own.map(({ uid, name }) => (
                <div key={uid}>
                  <label className="check">
                    <input
                      type="radio"
                      name={group}
                      checked={chosen === `layer:${uid}`}
                      onChange={choose(`layer:${uid}`)}
                    />
                    <span className="name">{name}</span>
                  </label>
                  <button
                    type="button"
                    className="icon-button"
                    aria-label={t.drop(name)}
                    title={t.drop(name)}
                    onClick={() => drop(uid)}
                  >
                    <X size={13} />
                  </button>
                </div>
              ))}
            </fieldset>
          )}
          <label className="check">
            <input
              type="checkbox"
              checked={names}
              onChange={(event) => withNames.set(event.target.checked)}
            />
            {t.withNames}
          </label>
          <p className="quiet">{own.length > 0 ? t.privacy : t.hint}</p>
        </Popover.Content>
      </Popover.Portal>
    </Popover.Root>
  );
}
