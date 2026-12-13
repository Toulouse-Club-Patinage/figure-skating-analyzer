import { describe, expect, it } from "vitest";
import { shouldGuardClick, type GuardedClick } from "../leaveGuard";

const ORIGIN = "http://localhost:5173";
const base: GuardedClick = {
  button: 0,
  modifier: false,
  defaultPrevented: false,
  kind: "link",
  href: `${ORIGIN}/patineurs`,
  target: null,
  download: false,
  origin: ORIGIN,
  currentPath: "/club/france-clubs",
};

describe("shouldGuardClick", () => {
  it("intercepte un lien interne vers une autre page", () => {
    expect(shouldGuardClick(base)).toBe(true);
  });

  it("intercepte un bouton marqué data-leave-guard (déconnexion)", () => {
    expect(shouldGuardClick({ ...base, kind: "button", href: null })).toBe(true);
  });

  it("laisse passer un lien vers la page courante", () => {
    expect(shouldGuardClick({ ...base, href: `${ORIGIN}/club/france-clubs` })).toBe(false);
    expect(shouldGuardClick({ ...base, href: `${ORIGIN}/club/france-clubs#equipe` })).toBe(false);
  });

  it("laisse passer un lien externe, un nouvel onglet ou un téléchargement", () => {
    expect(shouldGuardClick({ ...base, href: "https://example.org/x" })).toBe(false);
    expect(shouldGuardClick({ ...base, target: "_blank" })).toBe(false);
    expect(shouldGuardClick({ ...base, download: true })).toBe(false);
  });

  it("laisse passer un clic avec modificateur, un clic non principal ou déjà annulé", () => {
    expect(shouldGuardClick({ ...base, modifier: true })).toBe(false);
    expect(shouldGuardClick({ ...base, button: 1 })).toBe(false);
    expect(shouldGuardClick({ ...base, defaultPrevented: true })).toBe(false);
  });

  it("laisse passer un lien sans href", () => {
    expect(shouldGuardClick({ ...base, href: null })).toBe(false);
  });

  it("intercepte une autre page même si seule la requête diffère", () => {
    expect(shouldGuardClick({ ...base, href: `${ORIGIN}/club/france-clubs?x=1` })).toBe(true);
  });
});
