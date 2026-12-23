import { expect, test } from "vitest";
import { systemOf } from "./systemOf";

test("each browser says which system it runs on", () => {
  const agents = {
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/140.0": "windows",
    "Mozilla/5.0 (X11; Ubuntu; Linux x86_64; rv:140.0) Gecko/20100101 Firefox/140.0": "linux",
    "Mozilla/5.0 (X11; Linux aarch64) AppleWebKit/537.36 Chrome/140.0": "linux",
    "Mozilla/5.0 (Linux; Android 15; Pixel 9) AppleWebKit/537.36 Mobile": "other",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15": "other",
  };
  for (const [agent, system] of Object.entries(agents)) expect(systemOf(agent)).toBe(system);
});
