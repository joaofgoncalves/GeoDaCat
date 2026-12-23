import { useEffect } from "react";
import { en } from "../i18n/en";

/** What stays in the browser after GeoDaCat has quit. It comes back by itself. */
export function Gone() {
  useEffect(() => {
    let wasAway = false;
    const watch = window.setInterval(async () => {
      try {
        const answer = await fetch("/api/health", { cache: "no-store" });
        if (wasAway && answer.ok) window.location.reload();
      } catch {
        wasAway = true;
      }
    }, 1000);
    return () => window.clearInterval(watch);
  }, []);
  return (
    <main className="gone">
      <img src="/icon.svg" alt="" width={56} height={56} />
      <h1>{en.quit.title}</h1>
      <p>{en.quit.text}</p>
    </main>
  );
}
