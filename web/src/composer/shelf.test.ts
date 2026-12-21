import { describe, expect, it } from "vitest";
import type { Project } from "../api/client";
import type { MapEntry } from "./queries";
import { sorted, viewOf } from "./shelf";

const project = (id: number, name: string, parent_id: number | null = null): Project => ({
  ...{ id, name, parent_id, description: "", datasets: 0, maps: 0 },
});
const map = (name: string, where: number | null = null): MapEntry => ({
  ...{ uid: name, name, project: where, created_at: "", changed_at: "" },
  ...{ layers: 1, width: 210, height: 297 },
});
const projects = [project(1, "Água"), project(2, "Report", 1), project(3, "Roads")];
const maps = [map("Rivers 10", 2), map("Rivers 2", 1), map("Roads", 3), map("Sketch")];
const names = (found: MapEntry[]) => found.map((one) => one.name);

describe("the list of maps", () => {
  it("shows a project with those below it", () => {
    const view = viewOf(maps, projects, 1, "");
    expect(names(view.maps)).toEqual(["Rivers 10", "Rivers 2"]);
    expect(view.trail).toEqual(["Água"]);
    expect(maps.map(view.placeOf)).toEqual(["Água / Report", "Água", "Roads", null]);
  });

  it("shows those in no project, or all", () => {
    expect(names(viewOf(maps, projects, "none", "").maps)).toEqual(["Sketch"]);
    expect(viewOf(maps, projects, null, "").here).toBe(4);
  });

  it("shows everything when the project is gone or not known yet", () => {
    expect(viewOf(maps, projects, 9, "").here).toBe(4);
    expect(viewOf(maps, undefined, 1, "").here).toBe(4);
  });

  it("finds maps by words of their name or project, with or without accents", () => {
    expect(names(viewOf(maps, projects, null, "agua riv").maps)).toEqual(["Rivers 10", "Rivers 2"]);
    expect(viewOf(maps, projects, 1, "sketch")).toMatchObject({ maps: [], here: 2 });
  });

  it("puts numbers in the order of their value", () => {
    expect(names(sorted(maps, "name"))).toEqual(["Rivers 2", "Rivers 10", "Roads", "Sketch"]);
  });
});
