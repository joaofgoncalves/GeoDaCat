export const noDatabase = { host: "localhost", port: 5432, database: "", user: "" };

/** The parts of `postgresql://user@host:5432/name`. */
export function partsOf(address: string): typeof noDatabase {
  const [, user = "", host = "", port = "5432", database = ""] =
    /^postgresql:\/\/([^@]*)@(.*):(\d+)\/(.*)$/.exec(address) ?? [];
  return {
    host: host.replace(/^\[|\]$/g, ""),
    port: Number(port),
    database: decodeURIComponent(database),
    user: decodeURIComponent(user),
  };
}
