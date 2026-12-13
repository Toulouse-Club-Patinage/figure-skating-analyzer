import { describe, expect, it } from "vitest";
import { MAX_UPGRADE_OPTIONS, parseThreshold, toggleEngaged, upgradeLabel } from "../seasonRules";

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

describe("surclassement", () => {
  it("options 0 à 5 (bornes du serveur)", () => {
    expect(MAX_UPGRADE_OPTIONS).toEqual([0, 1, 2, 3, 4, 5]);
  });
  it("libellés", () => {
    expect(upgradeLabel(0)).toBe("Aucun");
    expect(upgradeLabel(1)).toBe("1 catégorie");
    expect(upgradeLabel(2)).toBe("2 catégories");
  });
});
