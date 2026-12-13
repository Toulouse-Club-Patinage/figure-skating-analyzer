import type { FrenchRankingProfile, FrLinkReport, FrRankingStatus } from "../api/client";

/** "2026-2027" → "2026-27" ; tout autre format est renvoyé tel quel. */
export function shortSeason(season: string): string {
  const m = /^(\d{4})-\d{2}(\d{2})$/.exec(season);
  return m ? `${m[1]}-${m[2]}` : season;
}

/** 2833 → « 2 833 ». */
function thousands(n: number): string {
  return String(n).replace(/\B(?=(\d{3})+(?!\d))/g, " ");
}

function licences(n: number): string {
  return n === 1 ? "1 licence" : `${thousands(n)} licences`;
}

/** « 2 833 licences, téléchargé le 13/12/2026 à 10:05. » */
export function rankingStatusSummary(status: FrRankingStatus): string {
  if (!status.fetched_at) return "Aucun classement téléchargé.";
  const d = new Date(status.fetched_at);
  const pad = (v: number) => String(v).padStart(2, "0");
  const date = `${pad(d.getDate())}/${pad(d.getMonth() + 1)}/${d.getFullYear()}`;
  const time = `${pad(d.getHours())}:${pad(d.getMinutes())}`;
  return `${licences(status.entries)}, téléchargé le ${date} à ${time}.`;
}

/** Résumé français d'un passage de rapprochement. */
export function linkReportMessage(report: FrLinkReport): string {
  const prefix =
    report.refreshed && report.entries !== undefined
      ? `Classement retéléchargé (${licences(report.entries)}). `
      : "";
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
  return prefix + (parts.length ? `${parts.join(", ")}.` : "Aucun nouveau rapprochement.");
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
