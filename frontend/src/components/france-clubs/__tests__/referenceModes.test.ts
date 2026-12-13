import { describe, expect, it } from "vitest";
import type { FcReferenceCell } from "../../../api/client";
import {
  allAutoReliable,
  allCsnpa,
  canToggle,
  formatScore,
  groupReferenceRows,
  modesFromCells,
  showWarning,
  warningText,
  withMode,
} from "../referenceModes";

function cell(key: string, division: string, over: Partial<FcReferenceCell> = {}): FcReferenceCell {
  return {
    key,
    division,
    csnpa: 40,
    auto_mean: 41.2,
    auto_count: 12,
    mode: "csnpa",
    effective: 40,
    reliable: true,
    ...over,
  };
}

const cells: FcReferenceCell[] = [
  cell("Novices dames", "D1"),
  cell("Novices dames", "D2", { auto_count: 0, auto_mean: null, reliable: false }),
  cell("Novices dames", "D3", { auto_count: 3, reliable: false, mode: "auto", effective: 22.4 }),
  cell("Minimes dames", "D1", { mode: "auto", effective: 41.2 }),
];

describe("groupReferenceRows", () => {
  it("regroupe par catégorie dans l'ordre d'apparition, une case par division", () => {
    const rows = groupReferenceRows(cells);
    expect(rows.map((r) => r.key)).toEqual(["Novices dames", "Minimes dames"]);
    expect(rows[0].cells.D3?.effective).toBe(22.4);
    expect(rows[1].cells.D2).toBeUndefined();
  });
});

describe("bascule et avertissement", () => {
  it("bascule impossible sans aucun score", () => {
    expect(canToggle(cells[0])).toBe(true);
    expect(canToggle(cells[1])).toBe(false);
  });

  it("⚠ seulement si des scores existent mais trop peu", () => {
    expect(showWarning(cells[0])).toBe(false); // fiable
    expect(showWarning(cells[1])).toBe(false); // aucun score
    expect(showWarning(cells[2])).toBe(true);
  });

  it("texte d'avertissement avec le seuil reçu", () => {
    expect(warningText(3, 8)).toBe(
      "Calcul peu fiable : seulement 3 scores de libre dans cette catégorie (seuil : 8).",
    );
    expect(warningText(1, 5)).toBe(
      "Calcul peu fiable : seulement 1 score de libre dans cette catégorie (seuil : 5).",
    );
  });
});

describe("cartes de modes envoyées au serveur", () => {
  it("modesFromCells reprend toutes les cases", () => {
    expect(modesFromCells(cells)).toEqual({
      "Novices dames": { D1: "csnpa", D2: "csnpa", D3: "auto" },
      "Minimes dames": { D1: "auto" },
    });
  });

  it("withMode change une seule case et renvoie la carte complète", () => {
    const m = withMode(cells, "Novices dames", "D1", "auto");
    expect(m["Novices dames"]).toEqual({ D1: "auto", D2: "csnpa", D3: "auto" });
    expect(m["Minimes dames"]).toEqual({ D1: "auto" });
    // pas de mutation
    expect(cells[0].mode).toBe("csnpa");
  });

  it("Tout en auto : seulement les cases fiables avec des scores", () => {
    expect(allAutoReliable(cells)).toEqual({
      "Novices dames": { D1: "auto", D2: "csnpa", D3: "csnpa" },
      "Minimes dames": { D1: "auto" },
    });
  });

  it("Tout en CSNPA : csnpa explicite partout", () => {
    expect(allCsnpa(cells)).toEqual({
      "Novices dames": { D1: "csnpa", D2: "csnpa", D3: "csnpa" },
      "Minimes dames": { D1: "csnpa" },
    });
  });
});

describe("formatScore", () => {
  it("virgule décimale, deux décimales, tiret si absent", () => {
    expect(formatScore(44.391)).toBe("44,39");
    expect(formatScore(null)).toBe("—");
  });
});
