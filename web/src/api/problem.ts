/** Something that did not work, in words for the user. */
export class Problem extends Error {
  constructor(
    message: string,
    /** The status of the answer, or 0 when there was none. */
    readonly status: number,
  ) {
    super(message);
  }
}
