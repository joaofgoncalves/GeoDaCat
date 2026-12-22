import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  api,
  type Change,
  type Edit,
  type SavedSearch,
  type Selection,
  unwrap,
} from "../api/client";
import { en } from "../i18n/en";
import { queryOf, type State, useAppState } from "../state/state";
import { NO_PLAN, type TagPlan } from "./TagLines";
import { saySaved } from "./words";

export const OTHERS = 20_000; // how often to look for changes that were made on other computers

/** Everything on the page that may look different after such a change. */
const AFFECTED = [
  ...["search", "map", "dataset", "tags", "projects", "searches", "changes", "themes"],
  "maps", // those of the composer
];

export const useTags = () =>
  useQuery({
    queryKey: ["tags"],
    queryFn: () => unwrap(api.GET("/api/tags")),
    refetchInterval: OTHERS,
  });

/** The tags of some datasets, with how many of these have each. */
export const useTagsAmong = (what: Selection) =>
  useQuery({
    queryKey: ["tags", "among", what],
    queryFn: () => unwrap(api.POST("/api/tags/among", { body: what })),
  });

export const useProjects = () =>
  useQuery({
    queryKey: ["projects"],
    queryFn: () => unwrap(api.GET("/api/projects")),
    refetchInterval: OTHERS,
  });

export const useSearches = () =>
  useQuery({
    queryKey: ["searches"],
    // The client forgets that corners of a polygon come in pairs.
    queryFn: () => unwrap(api.GET("/api/searches")) as Promise<SavedSearch[]>,
    refetchInterval: OTHERS,
  });

export const useSteps = () =>
  useQuery({ queryKey: ["changes"], queryFn: () => unwrap(api.GET("/api/changes")) });

/** Runs a change, tells what it did, and offers to take it back. */
export function useOrganise<T, R extends Change>(
  change: (input: T) => Promise<R>,
  say: (input: T, done: R) => string,
) {
  const client = useQueryClient();
  const [, dispatch] = useAppState();
  return useMutation({
    mutationFn: change,
    onSuccess: (done, input) => dispatch({ do: "notify", text: say(input, done), undo: done.undo }),
    onError: (error) => dispatch({ do: "notify", text: error.message, bad: true }),
    onSettled: () => {
      for (const key of AFFECTED) client.invalidateQueries({ queryKey: [key] });
    },
  });
}

export function useUndo() {
  const client = useQueryClient();
  const [, dispatch] = useAppState();
  return useMutation({
    mutationFn: (id: number) =>
      unwrap(api.POST("/api/changes/{batch_id}/undo", { params: { path: { batch_id: id } } })),
    onSuccess: () => dispatch({ do: "notify", text: en.changes.undone }),
    onError: (error) => dispatch({ do: "notify", text: error.message, bad: true }),
    onSettled: () => client.invalidateQueries(),
  });
}

interface TagChange {
  what: Selection;
  add?: string[];
  remove?: string[];
}

export const useChangeTags = () =>
  useOrganise(
    ({ what, add = [], remove = [] }: TagChange) =>
      unwrap(api.POST("/api/tags/change", { body: { what, add, remove } })),
    ({ add = [], remove = [] }, { changed }) =>
      changed === 0
        ? en.tags.nothing
        : add.length > 0
          ? en.tags.added(add, changed)
          : en.tags.removed(remove, changed),
  );

export const useRenameTag = () =>
  useOrganise(
    ({ id, name }: { id: number; name: string }) =>
      unwrap(api.PATCH("/api/tags/{tag_id}", { params: { path: { tag_id: id } }, body: { name } })),
    ({ name }) => en.tags.renamed(name),
  );

export const useRemoveTag = () =>
  useOrganise(
    ({ id }: { id: number; name: string }) =>
      unwrap(api.DELETE("/api/tags/{tag_id}", { params: { path: { tag_id: id } } })),
    ({ name }) => en.tags.gone(name),
  );

export const useEdit = () =>
  useOrganise(
    ({ what, edit, tags = NO_PLAN }: { what: Selection; edit: Partial<Edit>; tags?: TagPlan }) =>
      unwrap(
        api.POST("/api/datasets/edit", {
          body: { what, edit, add_tags: tags.add, remove_tags: tags.remove },
        }),
      ),
    ({ edit, tags = NO_PLAN }, { changed }) =>
      saySaved(Object.keys(edit).length > 0, tags.add, tags.remove, changed),
  );

/** Leaves datasets out of the results, or never does so, whatever they look like. */
export const useSetAside = () =>
  useOrganise(
    ({ what, aside }: { what: Selection; aside: boolean }) =>
      unwrap(api.POST("/api/datasets/edit", { body: { what, edit: { aside } } })),
    ({ aside }, { changed }) => (aside ? en.aside.hidden(changed) : en.aside.shown(changed)),
  );

interface Place {
  what: Selection;
  crs: string | null;
  ring: [number, number][] | null;
}

export const usePlace = () =>
  useOrganise(
    (body: Place) => unwrap(api.POST("/api/datasets/place", { body })),
    ({ crs, ring }, { changed }) =>
      changed === 0
        ? en.place.nothing
        : crs || ring
          ? en.place.placed(changed)
          : en.place.removed(changed),
  );

interface ProjectFields {
  name: string;
  parent_id?: number | null;
  description?: string;
}

export const useAddProject = () =>
  useOrganise(
    (body: ProjectFields) =>
      unwrap(api.POST("/api/projects", { body: { description: "", ...body } })),
    ({ name }) => en.projects.made(name),
  );

export const useChangeProject = () =>
  useOrganise(
    ({ id, ...body }: ProjectFields & { id: number }) =>
      unwrap(
        api.PUT("/api/projects/{project_id}", {
          params: { path: { project_id: id } },
          body: { description: "", ...body },
        }),
      ),
    ({ name }) => en.projects.changed(name),
  );

export const useRemoveProject = () =>
  useOrganise(
    ({ id }: { id: number; name: string }) =>
      unwrap(api.DELETE("/api/projects/{project_id}", { params: { path: { project_id: id } } })),
    ({ name }) => en.projects.removed(name),
  );

interface Items {
  id: number;
  name: string;
  what: Selection;
  action: "add" | "remove";
}

export const useProjectItems = () =>
  useOrganise(
    ({ id, what, action }: Items) =>
      unwrap(
        api.POST("/api/projects/{project_id}/items", {
          params: { path: { project_id: id } },
          body: { what, action },
        }),
      ),
    ({ name, action }, { changed }) =>
      action === "add" ? en.projects.added(name, changed) : en.projects.tookOut(name, changed),
  );

interface MapsMove {
  maps: string[];
  project: { id: number; name: string } | null;
}

export const useMoveMaps = () =>
  useOrganise(
    ({ maps, project }: MapsMove) =>
      unwrap(api.POST("/api/maps/move", { body: { maps, project: project?.id ?? null } })),
    ({ project }, { changed }) => en.maps.moved(changed, project?.name ?? null),
  );

export const useRemoveMaps = () =>
  useOrganise(
    (body: { maps: string[] }) => unwrap(api.POST("/api/maps/remove", { body })),
    (_, { changed }) => en.maps.removedSome(changed),
  );

interface FromFolders {
  source: number;
  folder?: number | null;
  levels?: number | null;
  name: string;
}

export const useProjectFromFolders = () =>
  useOrganise(
    ({ source, folder = null, levels = null }: FromFolders) =>
      unwrap(api.POST("/api/projects/from-folders", { body: { source, folder, levels } })),
    ({ name }, { changed }) => en.projects.madeFrom(name, changed),
  );

/** The search as it is now, in the form it is saved in. */
const asSaved = (state: State) => ({
  query: queryOf(state),
  view: {
    area_name: state.areaName,
    follow: state.follow,
    sort: state.sort,
    descending: state.descending,
  },
});

export const useSaveSearch = () => {
  const [state] = useAppState();
  return useOrganise(
    ({ name }: { name: string }) =>
      unwrap(api.POST("/api/searches", { body: { name, ...asSaved(state) } })),
    ({ name }) => en.searches.saved(name),
  );
};

export const useChangeSearch = () => {
  const [state] = useAppState();
  return useOrganise(
    ({ id, rename, replace }: { id: number; name: string; rename?: string; replace?: boolean }) =>
      unwrap(
        api.PATCH("/api/searches/{number}", {
          params: { path: { number: id } },
          body: { name: rename ?? null, ...(replace ? asSaved(state) : {}) },
        }),
      ),
    ({ name, rename }) => en.searches.changed(rename ?? name),
  );
};

export const useRemoveSearch = () =>
  useOrganise(
    ({ id }: { id: number; name: string }) =>
      unwrap(api.DELETE("/api/searches/{number}", { params: { path: { number: id } } })),
    ({ name }) => en.searches.removed(name),
  );

// ---------- themes ----------

export const useThemes = () =>
  useQuery({ queryKey: ["themes"], queryFn: () => unwrap(api.GET("/api/themes")) });

/** Words in the names of some datasets, by which others like them could be recognised. */
export const useWordsOf = (what: Selection, enabled: boolean) =>
  useQuery({
    queryKey: ["themes", "words", what],
    queryFn: () => unwrap(api.POST("/api/themes/suggestions", { body: what })),
    enabled,
  });

export const useTeach = () =>
  useOrganise(
    (body: { words: string[]; theme: string }) => unwrap(api.POST("/api/themes/words", { body })),
    ({ words, theme }) => en.themes.taught(words, theme),
  );

export const useForgetWord = () =>
  useOrganise(
    ({ word }: { word: string; shown: string }) =>
      unwrap(api.DELETE("/api/themes/words/{word}", { params: { path: { word } } })),
    ({ shown }) => en.themes.forgotten([shown]),
  );
