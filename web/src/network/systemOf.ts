/** The system of the computer in front of the user, as far as its browser says. */
export const systemOf = (agent: string): "windows" | "linux" | "other" =>
  /Windows/.test(agent)
    ? "windows"
    : /Linux|X11/.test(agent) && !/Android|CrOS/.test(agent)
      ? "linux"
      : "other";
