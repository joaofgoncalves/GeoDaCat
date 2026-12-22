import type { ListedInstitution, ListedService } from "../api/client";
import { grouped, plain } from "./choosing";
import type { ServiceKind } from "./facts";

export type Theme = ListedService["theme"];
export type Way = ListedService["ways"][number];

/** A service of the directory, with where it stands and the words that find it. */
export interface Offer {
  key: string;
  region: string;
  institution: string;
  long: string;
  section: string;
  heading: string;
  service: ListedService;
  words: string;
}

export interface Branch {
  key: string;
  name: string;
  note?: string;
  count: number;
  /** Either further branches or services. */
  branches: Branch[];
  offers: Offer[];
}

export function offersOf(
  directory: ListedInstitution[],
  themes: Record<Theme, string>,
  kinds: Record<ServiceKind, { short: string }>,
): Offer[] {
  return directory.flatMap(({ id, region, name, long, section, services }) =>
    services.map((service) => {
      const heading = service.topic || themes[service.theme];
      return {
        key: `${id}/${service.name}`,
        region,
        institution: name,
        long,
        section,
        heading,
        service,
        words: plain(
          [
            ...[name, long, section, heading, themes[service.theme], service.name],
            ...[service.original, service.about, service.area],
            ...service.ways.flatMap(({ kind, address }) => [kinds[kind].short, address]),
          ].join(" "),
        ),
      };
    }),
  );
}

/** Those with all of the words, in any order. */
export function matchingOffers(offers: Offer[], text: string, theme: Theme | ""): Offer[] {
  const words = plain(text).split(/\s+/).filter(Boolean);
  return offers.filter(
    (one) =>
      (!theme || one.service.theme === theme) && words.every((word) => one.words.includes(word)),
  );
}

export function themesIn(offers: Offer[]): Map<Theme, number> {
  const found = new Map<Theme, number>();
  for (const { service } of offers) found.set(service.theme, (found.get(service.theme) ?? 0) + 1);
  return found;
}

const FEW = 8; // a heading for every two or three services helps nobody

function parts(
  key: string,
  offers: Offer[],
  nameOf: (offer: Offer) => string,
  inside: (key: string, offers: Offer[]) => Pick<Branch, "branches" | "offers">,
): Pick<Branch, "branches" | "offers"> {
  const groups = grouped(offers, nameOf);
  if (groups.length < 2) return inside(key, offers);
  const branches = groups.map(([name, members]) => {
    const own = `${key}/${name}`;
    return { key: own, name, count: members.length, ...inside(own, members) };
  });
  return { branches, offers: [] };
}

/** Regions, institutions, parts of them, themes. A level with a single branch is left out. */
export function treeOf(offers: Offer[]): { region: string; branches: Branch[] }[] {
  return grouped(offers, (one) => one.region).map(([region, there]) => ({
    region,
    branches: grouped(there, (one) => one.institution).map(([name, members]) => ({
      key: name,
      name,
      note: members[0]?.long,
      count: members.length,
      ...parts(
        name,
        members,
        (one) => one.section,
        (key, some) =>
          some.length <= FEW
            ? { branches: [], offers: some }
            : parts(
                key,
                some,
                (one) => one.heading,
                (_, last) => ({ branches: [], offers: last }),
              ),
      ),
    })),
  }));
}

export const isAdded = ({ service }: Offer) => service.ways.some((way) => way.known !== null);
