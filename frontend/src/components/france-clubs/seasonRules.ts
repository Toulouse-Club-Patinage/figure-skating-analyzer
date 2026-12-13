import { FC_DIVISIONS } from "./referenceModes";

/** Surclassement maximal accepté par le serveur : 0 à 5 catégories (AGES − 1). */
export const MAX_UPGRADE_OPTIONS = [0, 1, 2, 3, 4, 5];

export function upgradeLabel(n: number): string {
  if (n === 0) return "Aucun";
  return n === 1 ? "1 catégorie" : `${n} catégories`;
}

/** Bascule une division engagée ; null si c'était la dernière (au moins une requise). */
export function toggleEngaged(engaged: string[], division: string): string[] | null {
  const next = engaged.includes(division)
    ? engaged.filter((d) => d !== division)
    : [...engaged, division];
  if (next.length === 0) return null;
  return FC_DIVISIONS.filter((d) => next.includes(d));
}

/** Seuil de fiabilité saisi : entier ≥ 1, sinon null. */
export function parseThreshold(raw: string): number | null {
  const t = raw.trim();
  if (!/^\d+$/.test(t)) return null;
  const n = Number(t);
  return n >= 1 ? n : null;
}
