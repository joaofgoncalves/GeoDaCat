import { useQuery } from "@tanstack/react-query";
import { api, unwrap } from "../api/client";
import { en } from "../i18n/en";

/** Says before a removal which maps would lose layers by it. */
export function LosingMaps({ source, missing = false }: { source: number; missing?: boolean }) {
  const maps = useQuery({
    queryKey: ["maps", "losing", source, missing],
    queryFn: () => unwrap(api.GET("/api/maps/losing", { params: { query: { source, missing } } })),
    staleTime: 0,
  }).data;
  if (!maps || maps.length === 0) return null;
  return (
    <p className="notice" role="status">
      {en.composer.losing(
        maps.slice(0, 5).map((map) => map.name),
        maps.length,
      )}
    </p>
  );
}
