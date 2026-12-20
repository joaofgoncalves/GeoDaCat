import type { Project } from "../api/client";

export interface Branch {
  project: Project;
  depth: number;
  trail: string[];
  children: Branch[];
}

/** The projects as a tree, each with the names that lead to it. */
export function treeOf(projects: Project[]): Branch[] {
  const below = new Map<number | null, Project[]>();
  for (const project of projects) {
    const siblings = below.get(project.parent_id);
    if (siblings) siblings.push(project);
    else below.set(project.parent_id, [project]);
  }
  const grow = (parent: number | null, depth: number, trail: string[]): Branch[] =>
    (below.get(parent) ?? []).map((project) => {
      const names = [...trail, project.name];
      return { project, depth, trail: names, children: grow(project.id, depth + 1, names) };
    });
  return grow(null, 0, []);
}

/** All branches from top to bottom, as they are listed. */
export const flat = (branches: Branch[]): Branch[] =>
  branches.flatMap((branch) => [branch, ...flat(branch.children)]);

/** Where a project may go: anywhere but into itself. */
export function possibleParents(branches: Branch[], id: number | null): Branch[] {
  return branches.flatMap((branch) =>
    branch.project.id === id ? [] : [branch, ...possibleParents(branch.children, id)],
  );
}
