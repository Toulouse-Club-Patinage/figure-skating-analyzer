import { describe, expect, it } from "vitest";
import { frenchRankingBadges, linkReportMessage, rankingStatusSummary, shortSeason } from "../frenchRanking";

describe("shortSeason", () => {
  it("abrège la seconde année", () => {
    expect(shortSeason("2026-2027")).toBe("2026-27");
  });
  it("laisse tel quel un format inattendu", () => {
    expect(shortSeason("2026")).toBe("2026");
  });
});

describe("linkReportMessage", () => {
  it("rien de nouveau", () => {
    expect(linkReportMessage({ linked: 0, pending: 0 })).toBe("Aucun nouveau rapprochement.");
  });
  it("singuliers", () => {
    expect(linkReportMessage({ linked: 1, pending: 1 })).toBe(
      "1 patineur rapproché, 1 rapprochement à valider.",
    );
  });
  it("pluriels", () => {
    expect(linkReportMessage({ linked: 3, pending: 0 })).toBe("3 patineurs rapprochés.");
    expect(linkReportMessage({ linked: 0, pending: 2 })).toBe("2 rapprochements à valider.");
  });
});

describe("frenchRankingBadges", () => {
  it("aucun badge sans profil", () => {
    expect(frenchRankingBadges(null, "2026-2027")).toEqual([]);
    expect(frenchRankingBadges(undefined, "2026-2027")).toEqual([]);
  });
  it("licence, filière, catégorie France Clubs de la saison", () => {
    expect(
      frenchRankingBadges(
        { licence_number: "123456", filiere: "Régionale", age_category: "Minime" },
        "2026-2027",
      ),
    ).toEqual(["French Ranking ✓ licence 123456", "Filière Régionale", "Minime (FC 2026-27)"]);
  });
  it("champs absents omis", () => {
    expect(
      frenchRankingBadges({ licence_number: "9", filiere: null, age_category: null }, undefined),
    ).toEqual(["French Ranking ✓ licence 9"]);
    expect(
      frenchRankingBadges({ licence_number: "9", filiere: null, age_category: "Novice" }, undefined),
    ).toEqual(["French Ranking ✓ licence 9", "Novice (FC)"]);
  });
});

describe("rankingStatusSummary", () => {
  it("aucun classement téléchargé", () => {
    expect(rankingStatusSummary({ url: null, fetched_at: null, entries: 0 })).toBe(
      "Aucun classement téléchargé.",
    );
  });
  it("date et nombre de licences", () => {
    expect(
      rankingStatusSummary({ url: "u", fetched_at: "2026-12-13T09:05:00+00:00", entries: 2833 }),
    ).toMatch(/^2 833 licences, téléchargé le 13\/12\/2026 à \d{2}:\d{2}\.$/);
  });
  it("singulier", () => {
    expect(
      rankingStatusSummary({ url: "u", fetched_at: "2026-12-13T09:05:00+00:00", entries: 1 }),
    ).toMatch(/^1 licence, /);
  });
});

describe("linkReportMessage avec retéléchargement", () => {
  it("mentionne le classement retéléchargé", () => {
    expect(
      linkReportMessage({ linked: 2, pending: 0, refreshed: true, entries: 2833 }),
    ).toBe("Classement retéléchargé (2 833 licences). 2 patineurs rapprochés.");
  });
});
