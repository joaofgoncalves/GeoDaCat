/** Seconds until a service that has failed is asked again. It may stumble for a moment, or be
 * down for days, and then it should not hear from us all the time. */
const PAUSES = [10, 30, 60, 300, 1800];

/** In milliseconds, after so many tries in vain. */
export const pauseAfter = (tries: number) =>
  1000 * (PAUSES[Math.min(Math.max(tries, 0), PAUSES.length - 1)] ?? 1800);
