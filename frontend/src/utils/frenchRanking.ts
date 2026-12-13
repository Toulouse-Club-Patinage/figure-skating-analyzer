import type { FrenchRankingProfile, FrLinkReport } from "../api/client";

/** "2026-2027" → "2026-27" ; tout autre format est renvoyé tel quel. */
export function shortSeason(season: string): string {
  const m = /^(\d{4})-\d{2}(\d{2})$/.exec(season);
  return m ? `${m[1]}-${m[2]}` : season;
}

/** Résumé français d'un passage de rapprochement. */
export function linkReportMessage(report: FrLinkReport): string {
  const parts: string[] = [];
  if (report.linked > 0) {
    parts.push(
      report.linked === 1 ? "1 patineur rapproché" : `${report.linked} patineurs rapprochés`,
    );
  }
  if (report.pending > 0) {
    parts.push(
      report.pending === 1
        ? "1 rapprochement à valider"
        : `${report.pending} rapprochements à valider`,
    );
  }
  return parts.length ? `${parts.join(", ")}.` : "Aucun nouveau rapprochement.";
}

/** Badges de la fiche patineur ; jamais de date de naissance (le profil n'en contient pas). */
export function frenchRankingBadges(
  profile: FrenchRankingProfile | null | undefined,
  season: string | undefined,
): string[] {
  if (!profile) return [];
  const badges = [`French Ranking ✓ licence ${profile.licence_number}`];
  if (profile.filiere) badges.push(`Filière ${profile.filiere}`);
  if (profile.age_category) {
    badges.push(`${profile.age_category} (FC${season ? ` ${shortSeason(season)}` : ""})`);
  }
  return badges;
}
