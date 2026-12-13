import { describe, expect, it } from "vitest";
import { loginPath, safeNext } from "./safeNext";

describe("safeNext", () => {
  it("keeps internal paths with query", () => {
    expect(safeNext("/autorisation?demande=abc")).toBe("/autorisation?demande=abc");
  });
  it("falls back to / for missing or external targets", () => {
    for (const bad of [null, "", "https://evil.example", "//evil.example", "/\\evil.example", "javascript:alert(1)"]) {
      expect(safeNext(bad)).toBe("/");
    }
  });
});

describe("loginPath", () => {
  it("renvoie vers la connexion en gardant la page demandée", () => {
    expect(loginPath("/club/france-clubs", "?saison=2026-2027&scenario=12")).toBe(
      "/login?next=%2Fclub%2Ffrance-clubs%3Fsaison%3D2026-2027%26scenario%3D12",
    );
  });
  it("pas de paramètre pour l'accueil", () => {
    expect(loginPath("/", "")).toBe("/login");
  });
  it("le chemin encodé repasse par safeNext", () => {
    const next = new URLSearchParams(loginPath("/a", "?b=1").split("?")[1]).get("next");
    expect(safeNext(next)).toBe("/a?b=1");
  });
});
