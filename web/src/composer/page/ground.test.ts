import { describe, expect, it } from "vitest";
import { above, areaOn, type Drawn, held, lieOf, placeAt, positionOf, under } from "./ground";

const R = 6_378_137;
const degrees = 180 / Math.PI;

/** A picture in the projection of web maps, as the server would describe it. */
function mercator(
  longitude: number,
  latitude: number,
  scale: number,
  [width, height]: [number, number] = [180, 120],
): Drawn {
  const side = 13;
  const northing = (lat: number) => R * Math.asinh(Math.tan(lat / degrees));
  const unit = scale / 1000 / Math.cos(latitude / degrees);
  const [x0, y0] = [(longitude / degrees) * R, northing(latitude)];
  const places = Array.from({ length: side * side }, (_, i) => {
    const across = ((i % side) / (side - 1)) * 2 - 1;
    const down = (Math.floor(i / side) / (side - 1)) * 2 - 1;
    const lon = ((x0 + across * width * unit) / R) * degrees;
    const lat = Math.atan(Math.sinh((y0 - down * height * unit) / R)) * degrees;
    const stretch = Math.cos(latitude / degrees) / Math.cos(lat / degrees);
    const place: [number, number, number, number] = [
      lon - 360 * Math.round(lon / 360),
      lat,
      stretch,
      stretch,
    ];
    return place;
  });
  return { centre: [longitude, latitude], scale, width, height, places };
}

describe("places on a drawn map", () => {
  const drawn = mercator(10, 60, 1_000_000);
  const view = { centre: [10, 60] as [number, number], scale: 1_000_000 };

  it("finds a place and its position again", () => {
    const place = placeAt(drawn, [40, -25]);
    const position = positionOf(drawn, [place?.[0] ?? 0, place?.[1] ?? 0]);
    expect(position?.[0]).toBeCloseTo(40, 3);
    expect(position?.[1]).toBeCloseTo(-25, 3);
    expect(placeAt(drawn, [400, 0])).toBeNull();
    expect(positionOf(drawn, [-120, 10])).toBeNull();
  });

  it("does not move a picture that shows what it should", () => {
    const lie = lieOf(drawn, view);
    expect(lie?.middle[0]).toBeCloseTo(0, 3);
    expect(lie?.larger[0]).toBeCloseTo(1, 6);
  });

  it("keeps the place under the pointer when the map is zoomed", () => {
    const pointer: [number, number] = [50, 30];
    const before = under(drawn, view, pointer) ?? [0, 0];
    const next = held(drawn, view, pointer, pointer, 400_000);
    const after = next && above(drawn, next, before);
    expect(next?.scale).toBe(400_000);
    expect(after?.[0]).toBeCloseTo(50, 2);
    expect(after?.[1]).toBeCloseTo(30, 2);
  });

  it("follows the hand, and agrees with the next picture", () => {
    const next = held(drawn, view, [0, 0], [60, 40]);
    // To the right and down: the map shows what lies to the west and north.
    expect(next?.centre[0]).toBeLessThan(10);
    expect(next?.centre[1]).toBeGreaterThan(60);
    const old = next && above(drawn, next, [10, 60]);
    expect(old?.[0]).toBeCloseTo(60, 1);
    expect(old?.[1]).toBeCloseTo(40, 1);
    const [lon = 0, lat = 0] = next?.centre ?? [];
    const later = above(mercator(lon, lat, 1_000_000), next ?? view, [10, 60]);
    expect(later?.[0]).toBeCloseTo(old?.[0] ?? 0, 1);
    expect(later?.[1]).toBeCloseTo(old?.[1] ?? 0, 1);
  });

  it("goes over the antimeridian", () => {
    const there = mercator(179.9, -17, 1_000_000);
    const next = held(there, { centre: [179.9, -17], scale: 1_000_000 }, [0, 0], [-50, 0]);
    expect(next?.centre[0]).toBeLessThan(-179);
    expect(above(there, next ?? view, [179.9, -17])?.[0]).toBeCloseTo(-50, 1);
  });

  it("draws the area of another map, also when that was drawn elsewhere", () => {
    const detail = mercator(10.2, 60.1, 100_000, [60, 40]);
    const frame = { scale: 200_000, box: { width: 60, height: 40 } };
    const near = areaOn(drawn, view, detail, frame);
    expect(near[2]?.[0]).toBeCloseTo(30 / 5, 1);
    expect(near[2]?.[1]).toBeCloseTo(20 / 5, 1);
    const far = areaOn(drawn, view, { ...detail, centre: [80, 0] }, frame);
    expect(far[0]).toEqual([-6, -4]);
  });
});
