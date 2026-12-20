/** `38.71234° N, 9.12345° W`, or with minutes and seconds. */
export function coordinates({ lng, lat }: { lng: number; lat: number }, minutes: boolean): string {
  const one = (value: number, [plus, minus]: [string, string]) =>
    `${minutes ? sexagesimal(Math.abs(value)) : `${Math.abs(value).toFixed(5)}°`} ${value < 0 ? minus : plus}`;
  return `${one(lat, ["N", "S"])}, ${one(lng, ["E", "W"])}`;
}

function sexagesimal(value: number): string {
  const tenths = Math.round(value * 36_000); // tenths of a second, so that nothing becomes 60
  const whole = (n: number) => String(n).padStart(2, "0");
  const seconds = (tenths % 600) / 10;
  return `${Math.floor(tenths / 36_000)}° ${whole(Math.floor(tenths / 600) % 60)}′ ${seconds.toFixed(1).padStart(4, "0")}″`;
}
