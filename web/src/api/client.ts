import createClient from "openapi-fetch";
import type { components, paths } from "./schema";

export type SystemReport = components["schemas"]["SystemReport"];

export const api = createClient<paths>({ baseUrl: window.location.origin });

/** Returns the data or throws with the server's own explanation. */
export async function unwrap<T>(request: Promise<{ data?: T; error?: unknown }>): Promise<T> {
  const { data, error } = await request;
  if (data !== undefined) return data;
  throw new Error(explain(error));
}

export function explain(error: unknown): string {
  if (typeof error === "object" && error !== null && "detail" in error) {
    if (typeof error.detail === "string") return error.detail;
  }
  return "The server gave an answer GeoDaCat does not understand.";
}
