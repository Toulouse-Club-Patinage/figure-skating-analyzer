import { FC_DIVISIONS } from "./referenceModes";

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
