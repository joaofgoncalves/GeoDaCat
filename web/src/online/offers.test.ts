import { describe, expect, test } from "vitest";
import type { ListedInstitution, ListedService } from "../api/client";
import { en } from "../i18n/en";
import { isAdded, matchingOffers, offersOf, themesIn, treeOf } from "./offers";

const service = (name: string, more: Partial<ListedService> = {}): ListedService => ({
  theme: "water",
  topic: "",
  name,
  original: "",
  about: "",
  area: "Portugal",
  ways: [{ kind: "wms", address: "https://maps.example.org/wms", known: null }],
  terms: "CC BY 4.0",
  terms_url: "",
  use: "free",
  credit: "",
  start: false,
  slow: false,
  zoom_in: false,
  from_zoom: 0,
  to_zoom: 19,
  silent: false,
  checked: "2026-12-22",
  ...more,
});

const institution = (
  id: string,
  services: ListedService[],
  more: Partial<ListedInstitution> = {},
): ListedInstitution => ({
  id,
  region: "Portugal",
  name: id,
  long: "",
  about: "",
  section: "",
  services,
  ...more,
});

const many = (theme: ListedService["theme"], count: number) =>
  Array.from({ length: count }, (_, i) => service(`${theme} ${i}`, { theme }));

const { themes } = en.services.directory;
const offers = (directory: ListedInstitution[]) => offersOf(directory, themes, en.services.kinds);

describe("the directory of services", () => {
  test("is searched by any word, without accents", () => {
    const all = offers([
      institution("DGT", [
        service("Land use maps", { original: "Carta de Uso e Ocupação do Solo" }),
        service("Wells", { ways: [{ kind: "wfs", address: "https://a.org/pocos", known: null }] }),
      ]),
    ]);
    const names = (text: string) => matchingOffers(all, text, "").map((one) => one.service.name);
    expect(names("ocupacao")).toEqual(["Land use maps"]);
    expect(names("OCUPAÇÃO dgt")).toEqual(["Land use maps"]);
    expect(names("wfs")).toEqual(["Wells"]);
    expect(names("pocos land")).toEqual([]);
    expect(names("  ")).toHaveLength(2);
  });

  test("is filtered by theme", () => {
    const all = offers([institution("DGT", [...many("sea", 2), ...many("water", 3)])]);
    expect(matchingOffers(all, "", "sea")).toHaveLength(2);
    expect([...themesIn(all)]).toEqual([
      ["sea", 2],
      ["water", 3],
    ]);
  });

  test("shows a few services at once, and many under their themes", () => {
    const tree = treeOf(
      offers([
        institution("Small", [...many("sea", 2), ...many("water", 3)]),
        institution("Large", [...many("sea", 6), ...many("water", 6)]),
        institution("One theme", many("sea", 20)),
      ]),
    );
    const [small, large, single] = tree[0]?.branches ?? [];
    expect(small?.offers).toHaveLength(5);
    expect(large?.branches.map((one) => [one.name, one.count])).toEqual([
      [themes.sea, 6],
      [themes.water, 6],
    ]);
    expect(large?.offers).toEqual([]);
    expect(single?.offers).toHaveLength(20);
  });

  test("puts the parts of an institution together", () => {
    const europe = { region: "Europe", name: "Copernicus" };
    const tree = treeOf(
      offers([
        institution("a", many("sea", 3), { ...europe, section: "Marine" }),
        institution("b", many("water", 2), { ...europe, section: "Land" }),
      ]),
    );
    expect(tree).toHaveLength(1);
    const [copernicus] = tree[0]?.branches ?? [];
    expect(copernicus?.count).toBe(5);
    expect(copernicus?.branches.map((one) => one.name)).toEqual(["Marine", "Land"]);
  });

  test("knows what is in the catalogue, whichever way it was added", () => {
    const ways: ListedService["ways"] = [
      { kind: "wms", address: "https://a.org/wms", known: null },
      { kind: "wfs", address: "https://a.org/wfs", known: 7 },
    ];
    const [added, other] = offers([institution("DGT", [service("A", { ways }), service("B")])]);
    expect(added && isAdded(added)).toBe(true);
    expect(other && isAdded(other)).toBe(false);
  });
});
