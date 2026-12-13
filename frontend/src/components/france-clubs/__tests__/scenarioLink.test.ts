import { describe, expect, it } from "vitest";
import { parseScenarioLink, scenarioSearch, scenarioUrl } from "../scenarioLink";
import { applyScenario } from "../workspace";

describe("scenarioUrl", () => {
  it("lien absolu vers le scénario", () => {
    expect(scenarioUrl("https://skatelab.example", "2026-2027", 12)).toBe(
      "https://skatelab.example/club/france-clubs?saison=2026-2027&scenario=12",
    );
  });
});

describe("parseScenarioLink", () => {
  it("lit saison et scénario", () => {
    expect(parseScenarioLink(new URLSearchParams("saison=2026-2027&scenario=12"))).toEqual({
      season: "2026-2027",
      scenarioId: 12,
    });
  });
  it("ignore un identifiant invalide ou une saison mal formée", () => {
    expect(parseScenarioLink(new URLSearchParams("saison=2026&scenario=abc"))).toEqual({
      season: null,
      scenarioId: null,
    });
    expect(parseScenarioLink(new URLSearchParams(""))).toEqual({ season: null, scenarioId: null });
  });
});

describe("scenarioSearch", () => {
  it("paramètres d'URL du scénario ouvert", () => {
    expect(scenarioSearch("2026-2027", { id: 4, name: "A" })).toEqual({ saison: "2026-2027", scenario: "4" });
  });
  it("aucun paramètre sans scénario ouvert", () => {
    expect(scenarioSearch("2026-2027", null)).toEqual({});
  });
});

describe("applyScenario", () => {
  it("ouvre la composition dans l'onglet Équipe et retient le scénario", () => {
    const calls: Record<string, unknown> = {};
    const rec = (k: string) => (v: unknown) => {
      calls[k] = v;
    };
    const composition = [{ skater_id: 1, division: "D1", age_category: "Novice", gender: "F" as const, role: "titular" as const }];
    const payload = { composition, reference_modes: {}, score_overrides: {}, rules: {} };
    applyScenario(
      {
        setComposition: rec("composition"),
        setSaved: rec("saved"),
        setScenario: rec("scenario"),
        setProposals: rec("proposals"),
        setDirty: rec("dirty"),
        openTab: rec("tab"),
        setOpenScenario: rec("open"),
      },
      { id: 7, name: "Plan B", payload },
    );
    expect(calls).toEqual({
      composition,
      saved: composition,
      scenario: payload,
      proposals: null,
      dirty: false,
      tab: "team",
      open: { id: 7, name: "Plan B" },
    });
  });
});
