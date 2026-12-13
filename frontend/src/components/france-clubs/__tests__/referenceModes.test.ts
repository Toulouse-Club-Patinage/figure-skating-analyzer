import { describe, expect, it } from "vitest";
import type { FcReferenceCell } from "../../../api/client";
import {
  allAutoReliable,
  allCsnpa,
  canToggle,
  formatScore,
  groupReferenceRows,
  showWarning,
  singleChange,
  visibleCells,
  warningText,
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
  cell("Minimes dames", "D2", { mode: "csnpa", reliable: true }),
];

describe("visibleCells", () => {
  it("masque les couples (hors périmètre v1)", () => {
    const withCouples = [...cells, cell("Couples novices", "D1")];
    expect(visibleCells(withCouples).map((c) => c.key)).not.toContain("Couples novices");
    expect(visibleCells(withCouples)).toHaveLength(cells.length);
  });
});

describe("groupReferenceRows", () => {
  it("regroupe par catégorie dans l'ordre d'apparition, une case par division", () => {
    const rows = groupReferenceRows(cells);
    expect(rows.map((r) => r.key)).toEqual(["Novices dames", "Minimes dames"]);
    expect(rows[0].cells.D3?.effective).toBe(22.4);
    expect(rows[1].cells.D3).toBeUndefined();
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

  it("⚠ seulement sur une case en calcul auto, pas en CSNPA", () => {
    const fewCsnpa = cell("Novices dames", "D3", { auto_count: 3, reliable: false, mode: "csnpa" });
    expect(showWarning(fewCsnpa)).toBe(false);
    expect(showWarning({ ...fewCsnpa, mode: "auto" })).toBe(true);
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

describe("changements envoyés au serveur (seulement les cases modifiées)", () => {
  it("singleChange : une seule case", () => {
    expect(singleChange("Novices dames", "D1", "auto")).toEqual({ "Novices dames": { D1: "auto" } });
  });

  it("Tout en auto : seulement les cases fiables avec des scores, les autres intactes", () => {
    expect(allAutoReliable(cells)).toEqual({
      "Novices dames": { D1: "auto" },
      "Minimes dames": { D1: "auto", D2: "auto" },
    });
  });

  it("Tout en CSNPA : seulement les cases actuellement en auto", () => {
    expect(allCsnpa(cells)).toEqual({
      "Novices dames": { D3: "csnpa" },
      "Minimes dames": { D1: "csnpa" },
    });
  });

  it("rien à envoyer → objet vide", () => {
    expect(allCsnpa([cells[0]])).toEqual({});
    expect(allAutoReliable([cells[1]])).toEqual({});
  });
});

describe("formatScore", () => {
  it("virgule décimale, deux décimales, tiret si absent", () => {
    expect(formatScore(44.391)).toBe("44,39");
    expect(formatScore(null)).toBe("—");
  });
});
