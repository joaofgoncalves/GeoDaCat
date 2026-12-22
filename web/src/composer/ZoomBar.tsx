import * as Menu from "@radix-ui/react-dropdown-menu";
import { ChevronDown, Crosshair, Minus, Plus } from "lucide-react";
import { type KeyboardEvent, useState } from "react";
import { en } from "../i18n/en";
import {
  changeFrame,
  groupedScale,
  type MapDocument,
  type MapFrame,
  readScale,
  SCALES,
  zoomed,
} from "./document";
import type { Steering } from "./page/steering";
import { useFit } from "./queries";

const t = en.composer;
const SMALL = 8.4; // powers of ten: the whole world on a page
const LARGE = 2; // and a single room

export const mapTitle = (frame: MapFrame) =>
  [t.mapRoles[frame.role], frame.letter].filter(Boolean).join(" ");

/** Zoom of the maps under the page, always at hand. Works on the chosen map, or on the first. */
export function ZoomBar({
  steering,
  frame,
  onChange,
  onChoose,
}: {
  steering: Steering;
  frame: MapFrame;
  onChange: (doc: MapDocument) => void;
  onChoose: (frame: string) => void;
}) {
  const { now, viewOf, show, done } = steering;
  const fit = useFit();
  const [problem, setProblem] = useState<string | null>(null);
  const [text, setText] = useState<string | null>(null); // while somebody types
  const maps = now.frames.filter((one) => one.role !== "locator");
  const to = (scale: number, isHeld = false) => {
    setProblem(null);
    const view = viewOf(frame.id);
    if (view) show(frame.id, { ...view, scale }, isHeld);
  };
  const step = (closer: boolean) => {
    const view = viewOf(frame.id);
    if (view) to(zoomed(view.scale, closer));
  };
  const typed = () => {
    const scale = text === null ? null : readScale(text);
    setText(null);
    if (scale) {
      to(scale);
      done();
    }
  };
  const keys = (event: KeyboardEvent) => {
    const closer = event.key === "ArrowRight" || event.key === "ArrowUp";
    if (!closer && event.key !== "ArrowLeft" && event.key !== "ArrowDown") return;
    event.preventDefault();
    step(closer);
  };
  const isLocked = frame.lock_scale;
  return (
    <div className="zoom-bar" role="toolbar" aria-label={t.zoomBar}>
      {maps.length > 1 && (
        <select
          aria-label={t.whichMap}
          title={t.whichMap}
          value={frame.id}
          onChange={(event) => onChoose(event.target.value)}
        >
          {maps.map((one) => (
            <option key={one.id} value={one.id}>
              {mapTitle(one)}
            </option>
          ))}
        </select>
      )}
      <button
        type="button"
        className="icon-button"
        disabled={isLocked}
        aria-label={t.farther}
        title={t.farther}
        onClick={() => step(false)}
      >
        <Minus size={15} />
      </button>
      <input
        type="range"
        aria-label={t.zoomSlider}
        aria-valuetext={`1 : ${groupedScale(frame.scale)}`}
        disabled={isLocked}
        min={-SMALL}
        max={-LARGE}
        step={0.005}
        value={-Math.log10(frame.scale)}
        onChange={(event) => to(10 ** -event.target.valueAsNumber, true)}
        onPointerUp={done}
        onPointerCancel={done}
        onBlur={done}
        onKeyDown={keys}
        // Home, End and the page keys, which the browser answers.
        onKeyUp={(event) => !event.key.startsWith("Arrow") && done()}
      />
      <button
        type="button"
        className="icon-button"
        disabled={isLocked}
        aria-label={t.closer}
        title={t.closer}
        onClick={() => step(true)}
      >
        <Plus size={15} />
      </button>
      <span className="scale-box">
        <span aria-hidden="true">1 :</span>
        <input
          aria-label={t.mapScale}
          disabled={isLocked}
          value={text ?? groupedScale(frame.scale)}
          onFocus={(event) => event.target.select()}
          onChange={(event) => setText(event.target.value)}
          onBlur={typed}
          onKeyDown={(event) => {
            if (event.key === "Enter") typed();
            else if (event.key === "Escape") setText(null);
          }}
        />
        <Menu.Root>
          <Menu.Trigger
            className="icon-button"
            disabled={isLocked}
            aria-label={t.roundScales}
            title={t.roundScales}
          >
            <ChevronDown size={13} />
          </Menu.Trigger>
          <Menu.Portal>
            <Menu.Content className="menu scales" side="top" align="end" collisionPadding={8}>
              {SCALES.map((scale) => (
                <Menu.Item
                  key={scale}
                  onSelect={() => {
                    to(scale);
                    done();
                  }}
                >
                  1 : {groupedScale(scale)}
                </Menu.Item>
              ))}
            </Menu.Content>
          </Menu.Portal>
        </Menu.Root>
      </span>
      <button
        type="button"
        className="plain"
        disabled={frame.lock_centre || isLocked || fit.isPending || now.layers.length === 0}
        onClick={() =>
          fit.mutate(
            { document: now, frame: frame.id },
            {
              onSuccess: ({ centre, scale }) => {
                setProblem(null);
                onChange(changeFrame(now, frame.id, { centre: centre as [number, number], scale }));
              },
              onError: (error) => setProblem(error.message),
            },
          )
        }
      >
        <Crosshair size={14} /> {t.fit}
      </button>
      {problem && (
        <span className="bad" role="alert">
          {problem}
        </span>
      )}
    </div>
  );
}
