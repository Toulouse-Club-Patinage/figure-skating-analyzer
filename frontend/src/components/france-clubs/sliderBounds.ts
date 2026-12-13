import type { FcLevel } from "../../api/client";

/** Arrondi au dixième, borné à [0, max]. */
export function clampScore(v: number, max: number): number {
  if (!Number.isFinite(v)) return 0;
  const rounded = Math.round(v * 10) / 10;
  return Math.min(max, Math.max(0, rounded));
}

/** Le score a été ajusté à la main par l'entraîneur. */
export function isAdjusted(override: number | null): boolean {
  return override !== null;
}

export function scoreSource(override: number | null, auto: number | null): "auto" | "ajusté" | "à saisir" {
  if (isAdjusted(override)) return "ajusté";
  return auto != null ? "auto" : "à saisir";
}

/** Position (0-100 %) du repère gris de la valeur auto sur le curseur. */
export function markerPercent(auto: number, max: number): number {
  if (!(max > 0)) return 0;
  return Math.min(100, Math.max(0, (auto / max) * 100));
}

const LEVEL_LABELS: Record<FcLevel, string> = {
  N: "National",
  F: "Fédéral",
  R: "Régional",
  R3: "Régional R3",
};

export function levelLabel(level: FcLevel | null): string {
  return level ? LEVEL_LABELS[level] : "—";
}

export const FC_LEVELS: FcLevel[] = ["N", "F", "R", "R3"];
export const FC_AGES = ["Poussin", "Benjamin", "Minime", "Novice", "Junior", "Senior"] as const;
