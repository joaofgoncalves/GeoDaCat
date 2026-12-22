import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { changeFrame, type MapDocument, tidyScale } from "../document";
import type { View } from "./ground";

/** Milliseconds without another movement after which a movement counts as finished. */
const REST = 350;
/** And after which the server is asked for the picture, although the hand may go on. */
const PAUSE = 120;
const MOVING = /^(Arrow\w+|[+-]|Shift)$/; // keys that go on with a movement

interface Movement {
  base: MapDocument;
  frame: string;
  view: View;
}

export interface Steering {
  /** The page as it is at this moment, in the middle of a movement too. */
  now: MapDocument;
  /** The page that is worth drawing. It follows as soon as the hand pauses. */
  asked: MapDocument;
  isMoving: boolean;
  /** What a map shows, exactly, although this page may not be on the screen yet. */
  viewOf: (frame: string) => View | null;
  /** Moves a map at once. Ends by itself, unless the hand is still on it. */
  show: (frame: string, view: View, isHeld?: boolean) => void;
  /** Makes one step for Undo of everything since the movement began. */
  done: () => void;
  drop: () => void;
}

const applied = ({ base, frame, view }: Movement) =>
  changeFrame(base, frame, { centre: view.centre, scale: tidyScale(view.scale) });

/**
 * Moving and zooming maps without waiting: the movement stays here, and only its end changes the
 * document. What else changes the document meanwhile, such as Undo, wins.
 */
export function useSteering(doc: MapDocument, onChange?: (doc: MapDocument) => void): Steering {
  const [shown, setShown] = useState<Movement | null>(null);
  const movement = useRef<Movement | null>(null); // may be ahead of what is on the screen
  const timer = useRef(0);
  const outside = useRef({ doc, onChange });
  outside.current = { doc, onChange };

  const current = useCallback(
    () => (movement.current?.base === outside.current.doc ? movement.current : null),
    [],
  );
  const drop = useCallback(() => {
    window.clearTimeout(timer.current);
    movement.current = null;
    setShown(null);
  }, []);
  const done = useCallback(() => {
    const last = current();
    drop();
    if (last) outside.current.onChange?.(applied(last));
  }, [current, drop]);
  const show = useCallback(
    (frame: string, view: View, isHeld = false) => {
      const last = current();
      if (last && last.frame !== frame) done();
      movement.current = { base: outside.current.doc, frame, view };
      setShown(movement.current);
      window.clearTimeout(timer.current);
      if (!isHeld) timer.current = window.setTimeout(done, REST);
    },
    [current, done],
  );
  const viewOf = useCallback(
    (id: string): View | null => {
      const last = current();
      if (last?.frame === id) return last.view; // not rounded, so that small steps add up
      const { doc: before } = outside.current;
      const frame = (last ? applied(last) : before).frames.find((one) => one.id === id);
      return frame ? { centre: frame.centre, scale: frame.scale } : null;
    },
    [current],
  );
  useEffect(() => done, [done]);
  // Whatever the user does next builds on the movement, so it is finished first.
  const isBusy = shown !== null;
  useEffect(() => {
    if (!isBusy) return;
    const pressed = (event: KeyboardEvent) => {
      if (event.ctrlKey || !MOVING.test(event.key)) done();
    };
    window.addEventListener("pointerdown", done, true);
    window.addEventListener("keydown", pressed, true);
    return () => {
      window.removeEventListener("pointerdown", done, true);
      window.removeEventListener("keydown", pressed, true);
    };
  }, [isBusy, done]);

  const live = shown?.base === doc ? shown : null;
  const now = useMemo(() => (live ? applied(live) : doc), [live, doc]);
  const [paused, setPaused] = useState(doc);
  useEffect(() => {
    if (now === doc) return setPaused(doc);
    const pause = window.setTimeout(() => setPaused(now), PAUSE);
    return () => window.clearTimeout(pause);
  }, [now, doc]);
  return {
    now,
    asked: now === doc ? doc : paused,
    isMoving: live !== null,
    viewOf,
    show,
    done,
    drop,
  };
}
