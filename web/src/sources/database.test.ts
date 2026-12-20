import { expect, test } from "vitest";
import { partsOf } from "./database";

test("an address of a database is taken apart", () => {
  expect(partsOf("postgresql://me%40work@db.example.org:5433/gis%20data")).toEqual({
    host: "db.example.org",
    port: 5433,
    database: "gis data",
    user: "me@work",
  });
  expect(partsOf("postgresql://me@[::1]:5432/gis").host).toBe("::1");
});
