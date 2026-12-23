import createClient from "openapi-fetch";
import { en } from "../i18n/en";
import { Problem } from "./problem";
import type { components, paths } from "./schema";

type Schemas = components["schemas"];
export type SystemReport = Schemas["SystemReport"];
export type Source = Schemas["Source"];
export type SourceOptions = Schemas["SourceOptions"];
export type NewSource = Pick<Schemas["NewSource"], "path"> & Partial<Schemas["NewSource"]>;
export type SourceChange = Partial<Schemas["SourceChange"]>;
export type Access = Schemas["Access"];
export type Schedule = Schemas["Schedule"];
export type Basemaps = Schemas["Basemaps"];
export type Service = Schemas["Service"];
export type ServiceLayer = Schemas["ServiceLayer"];
export type ShelvedLayer = Schemas["ShelvedLayer"];
export type FoundService = Schemas["FoundService"];
export type ListedInstitution = Schemas["ListedInstitution"];
export type ListedService = Schemas["ListedService"];
export type Question = Partial<Schemas["Question"]> & { address: string };
export type NewService = Partial<Schemas["NewService"]> &
  Pick<Schemas["NewService"], "kind" | "address">;
export type ServiceChange = Partial<Schemas["ServiceChange"]>;
export type Places = Schemas["Places"];
export type Pace = Schemas["Pace"];
export type CatalogueContents = Schemas["CatalogueContents"];
export type CataloguePlace = Schemas["CataloguePlace"];
export type Verdict = Schemas["Verdict"];
export type Problems = Schemas["Problems"];
export type Dismissal = Pick<Schemas["Dismissal"], "source" | "group"> &
  Partial<Schemas["Dismissal"]>;
export type ScanRun = Schemas["ScanRun"];
export type Folder = Schemas["Folder"];
export type Item = Schemas["Item"];
export type Details = Schemas["Details"];
export type Results = Schemas["Results"];
export type Facets = NonNullable<Results["facets"]>;
export type MapAnswer = Schemas["MapAnswer"];
export type Rows = Schemas["Rows"];
export type Column = Schemas["Column"];
export type Row = Schemas["Row"];
export type Cell = Row["cells"][number];
export type FoundPlace = Schemas["Place"];
export type Query = Schemas["Query"];
export type Choices = Schemas["Choices"];
export type Area = NonNullable<Query["area"]>;
export type Relation = NonNullable<Query["relation"]>;
export type SortKey = NonNullable<Schemas["SearchRequest"]["sort"]>;
export type Kind = Item["kind"];
export type Selection = Schemas["Selection"];
export type Change = Schemas["Change"];
export type Tag = Schemas["Tag"];
export type Edit = Schemas["Edit"];
export type Project = Schemas["Project"];
export type SavedSearch = Schemas["SavedSearch"];
export type Step = Schemas["Step"];
export type TrialState = Schemas["TrialState"];
export type FilesOutcome = Schemas["FilesOutcome"];
export type Level = FilesOutcome["pairs"][number]["level"];
export type Look = Required<Schemas["Look"]>;
export type ImageView = Omit<Schemas["ImageView"], "looks"> & { looks: Look[] };
export type Statistics = Schemas["Statistics"];
export type Values = Schemas["Values"];
export type BackupState = Schemas["BackupState"];
export type BackupSettings = Schemas["BackupSettings"];

export const api = createClient<paths>({ baseUrl: window.location.origin });

/** Returns the data or throws with the server's own explanation. */
export async function unwrap<T>(
  request: Promise<{ data?: T; error?: unknown; response?: Response }>,
): Promise<T> {
  const { data, error, response } = await request.catch((fault: unknown) => {
    // What the browser says is "Failed to fetch".
    throw fault instanceof TypeError ? new Problem(en.status.away, 0) : fault;
  });
  if (error !== undefined) throw new Problem(explain(error), response?.status ?? 0);
  return data as T;
}

export function explain(error: unknown): string {
  if (typeof error === "object" && error !== null && "detail" in error) {
    if (typeof error.detail === "string") return error.detail;
  }
  return "The server gave an answer GeoDaCat does not understand.";
}
