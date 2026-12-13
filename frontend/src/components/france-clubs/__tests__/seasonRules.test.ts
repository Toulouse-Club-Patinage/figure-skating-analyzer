import { describe, expect, it } from "vitest";
import { parseThreshold, priorityChoices, toggleEngaged } from "../seasonRules";

describe("toggleEngaged", () => {
  it("ajoute une division dans l'ordre D1, D2, D3", () => {
    expect(toggleEngaged(["D3", "D1"], "D2")).toEqual(["D1", "D2", "D3"]);
  });
  it("retire une division", () => {
    expect(toggleEngaged(["D1", "D2", "D3"], "D1")).toEqual(["D2", "D3"]);
  });
  it("refuse de retirer la dernière division engagée", () => {
    expect(toggleEngaged(["D2"], "D2")).toBeNull();
  });
});

describe("parseThreshold", () => {
  it("entier ≥ 1", () => {
    expect(parseThreshold("8")).toBe(8);
    expect(parseThreshold(" 12 ")).toBe(12);
  });
  it("refuse 0, négatif, décimal, vide, texte", () => {
    for (const v of ["0", "-2", "2.5", "", "abc"]) expect(parseThreshold(v)).toBeNull();
  });
});

describe("priorityChoices", () => {
  it("propose « aucune » puis les seules divisions engagées", () => {
    expect(priorityChoices(["D1", "D3"])).toEqual([
      { value: "", label: "Aucune (total maximal)" },
      { value: "D1", label: "D1 d'abord" },
      { value: "D3", label: "D3 d'abord" },
    ]);
  });
});
