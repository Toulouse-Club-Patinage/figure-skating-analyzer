import { describe, expect, it } from "vitest";
import { parseScenarioLink, scenarioUrl } from "../scenarioLink";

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
