/** Saves a map by itself, one version after the other, and never lets go of what the user did.
 *
 * Without a connection it tries again until it works. When another window has saved meanwhile, the
 * changes of both are brought together (`rebase`). */
import { Problem } from "../api/problem";
import { rebase, same } from "./rebase";

export const QUIET = 1000; // milliseconds after the last change, then it is saved
const PATIENCE = [2, 5, 10, 30]; // seconds until the next try

export type SaveState = "saved" | "saving" | "unsaved";

export interface Kept<T> {
  revision: number;
  document: T;
}

interface Doors<T> {
  save: (revision: number, document: T) => Promise<{ revision: number }>;
  load: () => Promise<Kept<T>>;
  onState: (state: SaveState) => void;
  /** Said once, not at every try. */
  onProblem: (problem: Error) => void;
  /** Another window has changed the map: from `base`, which both know, to `now`. */
  onOther: (base: T, now: T) => void;
  onSaved: (kept: Kept<T>) => void;
}

export class Saver<T> {
  private wanted: T;
  private running: Promise<boolean> | null = null;
  private timer: ReturnType<typeof setTimeout> | null = null;
  private tries = 0;

  constructor(
    private kept: Kept<T>,
    private readonly doors: Doors<T>,
  ) {
    this.wanted = kept.document;
  }

  get revision() {
    return this.kept.revision;
  }

  /** Whether closing the window now would lose something. */
  get isOpen() {
    return this.running !== null || !same(this.wanted, this.kept.document);
  }

  /** The last try has failed. */
  get isStuck() {
    return this.tries > 0;
  }

  get latest() {
    return this.wanted;
  }

  want(document: T) {
    this.wanted = document;
    if (this.running) return; // looks for itself when it is done
    if (same(document, this.kept.document)) {
      this.stop();
      this.doors.onState("saved");
      return;
    }
    this.doors.onState("unsaved");
    this.later(QUIET);
  }

  /** Saves at once. Says whether everything is kept now. */
  now(): Promise<boolean> {
    this.stop();
    this.running ??= this.run().finally(() => {
      this.running = null;
    });
    return this.running;
  }

  /** What another part of the program has read or changed. */
  heard(news: Kept<T>) {
    if (this.running || news.revision <= this.kept.revision) return;
    this.take(news);
  }

  private take(news: Kept<T>) {
    const base = this.kept.document;
    this.kept = news;
    this.wanted = rebase(base, this.wanted, news.document);
    this.doors.onOther(base, news.document);
  }

  private stop() {
    if (this.timer) clearTimeout(this.timer);
    this.timer = null;
  }

  private later(milliseconds: number) {
    this.stop();
    this.timer = setTimeout(() => void this.now(), milliseconds);
  }

  private async run(): Promise<boolean> {
    let meetings = 0;
    while (!same(this.wanted, this.kept.document)) {
      const document = this.wanted;
      this.doors.onState("saving");
      try {
        const { revision } = await this.doors.save(this.kept.revision, document);
        this.kept = { revision, document };
        this.tries = 0;
        this.doors.onSaved(this.kept);
      } catch (error) {
        let problem = error;
        if (error instanceof Problem && error.status === 409 && meetings++ < 5) {
          try {
            this.take(await this.doors.load());
            continue;
          } catch (second) {
            problem = second;
          }
        }
        this.failed(problem instanceof Error ? problem : new Error(String(problem)));
        return false;
      }
    }
    this.doors.onState("saved");
    return true;
  }

  private failed(problem: Error) {
    this.doors.onState("unsaved");
    if (this.tries === 0) this.doors.onProblem(problem);
    // What the server refuses, it refuses again. The next change is a new chance.
    if (problem instanceof Problem && problem.status >= 400 && problem.status < 500) return;
    const wait = PATIENCE[Math.min(this.tries, PATIENCE.length - 1)] ?? 30;
    this.tries += 1;
    this.later(wait * 1000);
  }
}
