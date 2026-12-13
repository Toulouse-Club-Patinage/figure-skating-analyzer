import { describe, expect, it } from "vitest";
import type { FcEntry, FcReferenceCell, FcScenarioPayload, FcSkater } from "../../../api/client";
import { diffScenarios, scenarioToSettings } from "../scenarioDiff";

const names: Record<number, string> = { 1: "Léa Moreau", 2: "Margot Blanc", 3: "Chloé Bernard", 4: "Inès Petit" };
const e = (skater_id: number, division: string, age_category = "Novice", role: FcEntry["role"] = "titular"): FcEntry => ({
  skater_id, division, age_category, gender: "F", role,
});
const payload = (p: Partial<FcScenarioPayload> = {}): FcScenarioPayload => ({
  composition: [], reference_modes: {}, score_overrides: {}, rules: {}, ...p,
});

describe("diffScenarios", () => {
  it("rien de différent → aucune ligne", () => {
    const a = payload({ composition: [e(1, "D1"), e(2, "D2")] });
    const b = payload({ composition: [e(2, "D2"), e(1, "D1")] });
    expect(diffScenarios(a, b, names)).toEqual([]);
  });

  it("entrées et sorties par division", () => {
    const a = payload({ composition: [e(2, "D1")] });
    const b = payload({ composition: [e(1, "D1")] });
    expect(diffScenarios(a, b, names)).toEqual(["D1 : Léa Moreau entre", "D1 : Margot Blanc sort"]);
  });

  it("remplaçant·e signalé·e", () => {
    const b = payload({ composition: [e(4, "D2", "Minime", "substitute")] });
    expect(diffScenarios(payload(), b, names)).toEqual(["D2 : Inès Petit entre (remplaçant·e)"]);
  });

  it("changement de catégorie et de rôle", () => {
    const a = payload({ composition: [e(4, "D2", "Minime"), e(3, "D1")] });
    const b = payload({ composition: [e(4, "D2", "Novice"), e(3, "D1", "Novice", "substitute")] });
    expect(diffScenarios(a, b, names)).toEqual([
      "D1 : Chloé Bernard passe remplaçant·e",
      "D2 : Inès Petit change de catégorie (Minime F → Novice F)",
    ]);
  });

  it("références dont le mode diffère (absent = CSNPA)", () => {
    const a = payload({ reference_modes: { "Minimes dames": { D3: "auto" } } });
    const b = payload({ reference_modes: { "Novices dames": { D2: "auto" } } });
    expect(diffScenarios(a, b, names)).toEqual([
      "D2 Novices dames : CSNPA → calcul",
      "D3 Minimes dames : calcul → CSNPA",
    ]);
  });

  it("scores ajustés différents (absent = auto)", () => {
    const a = payload({ score_overrides: { "3": 45, "4": 30 } });
    const b = payload({ score_overrides: { "4": 31.5, "2": 20 } });
    expect(diffScenarios(a, b, names)).toEqual([
      "Margot Blanc : auto → 20,00",
      "Chloé Bernard : 45,00 → auto",
      "Inès Petit : 30,00 → 31,50",
    ]);
  });

  it("nom inconnu → identifiant", () => {
    const b = payload({ composition: [e(9, "D3")] });
    expect(diffScenarios(payload(), b, names)).toEqual(["D3 : patineur n° 9 entre"]);
  });
});

describe("scenarioToSettings", () => {
  const cell = (key: string, division: string, mode: "csnpa" | "auto"): FcReferenceCell => ({
    key, division, csnpa: 40, auto_mean: 41, auto_count: 10, mode, effective: 40, reliable: true,
  });
  const skater = (skater_id: number, score_override: number | null) =>
    ({ skater_id, score_override }) as FcSkater;

  it("remplace les réglages partagés : CSNPA, auto et défauts explicites", () => {
    const cells = [cell("Novices dames", "D2", "auto"), cell("Minimes dames", "D3", "csnpa")];
    const skaters = [skater(1, 45), skater(2, null), skater(3, 20)];
    const p = payload({
      reference_modes: { "Minimes dames": { D3: "auto" } },
      score_overrides: { "3": 25, "4": 12 },
      rules: { max_upgrade: 2 },
    });
    expect(scenarioToSettings(p, cells, skaters)).toEqual({
      reference_modes: { "Minimes dames": { D3: "auto" }, "Novices dames": { D2: "csnpa" } },
      score_overrides: { "1": null, "3": 25, "4": 12 },
      rules: { allow_r3_in_d1: false, max_upgrade: 2, engaged_divisions: ["D1", "D2", "D3"], reliability_threshold: 8 },
    });
  });

  it("recalculé avec les réglages partagés du moment (ajustement posé après l'ouverture)", () => {
    const p = payload({ score_overrides: { "3": 25 } });
    const before = scenarioToSettings(p, [], [skater(1, null)]);
    const after = scenarioToSettings(p, [], [skater(1, 40)]);
    expect(before.score_overrides).toEqual({ "3": 25 });
    expect(after.score_overrides).toEqual({ "1": null, "3": 25 });
  });

  it("clé absente du payload → réglages partagés conservés", () => {
    const p = { composition: [] } as unknown as FcScenarioPayload;
    expect(scenarioToSettings(p, [cell("Novices dames", "D2", "auto")], [skater(1, 45)])).toEqual({});
  });
});
