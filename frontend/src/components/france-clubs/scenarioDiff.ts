import type {
  FcEntry,
  FcReferenceCell,
  FcReferenceModes,
  FcRules,
  FcScenario,
  FcSettingsOverride,
  FcSkater,
} from "../../api/client";
import { FC_DIVISIONS, formatScore } from "./referenceModes";

export const DEFAULT_RULES: FcRules = {
  allow_r3_in_d1: false,
  max_upgrade: 1,
  engaged_divisions: ["D1", "D2", "D3"],
  reliability_threshold: 8,
};

type Payload = FcScenario["payload"];

const MODE_LABEL: Record<string, string> = { csnpa: "CSNPA", auto: "calcul" };

function byDivision(composition: FcEntry[] | undefined, division: string): Map<number, FcEntry> {
  const out = new Map<number, FcEntry>();
  for (const e of composition ?? []) if (e.division === division && !out.has(e.skater_id)) out.set(e.skater_id, e);
  return out;
}

const roleSuffix = (e: FcEntry) => (e.role === "substitute" ? " (remplaçant·e)" : "");

/**
 * Différences de `a` vers `b`, en lignes françaises : entrées/sorties et changements
 * par division, références dont le mode diffère (absent = CSNPA), scores ajustés
 * différents (absent = auto).
 */
export function diffScenarios(a: Payload, b: Payload, names: Record<number, string>): string[] {
  const name = (id: number) => names[id] ?? `patineur n° ${id}`;
  const lines: string[] = [];

  for (const d of FC_DIVISIONS) {
    const ea = byDivision(a.composition, d);
    const eb = byDivision(b.composition, d);
    const ids = [...new Set([...ea.keys(), ...eb.keys()])].sort((x, y) => x - y);
    for (const id of ids) {
      const x = ea.get(id);
      const y = eb.get(id);
      if (!x && y) lines.push(`${d} : ${name(id)} entre${roleSuffix(y)}`);
      else if (x && !y) lines.push(`${d} : ${name(id)} sort${roleSuffix(x)}`);
      else if (x && y) {
        if (x.role !== y.role) {
          lines.push(`${d} : ${name(id)} passe ${y.role === "titular" ? "titulaire" : "remplaçant·e"}`);
        }
        if (x.age_category !== y.age_category || x.gender !== y.gender) {
          lines.push(
            `${d} : ${name(id)} change de catégorie (${x.age_category} ${x.gender} → ${y.age_category} ${y.gender})`,
          );
        }
      }
    }
  }

  const modeOf = (m: FcReferenceModes | undefined, key: string, div: string) => m?.[key]?.[div] ?? "csnpa";
  const cells: [string, string][] = [];
  for (const m of [a.reference_modes, b.reference_modes]) {
    for (const [key, byDiv] of Object.entries(m ?? {})) {
      for (const div of Object.keys(byDiv)) {
        if (!cells.some(([k, dd]) => k === key && dd === div)) cells.push([key, div]);
      }
    }
  }
  cells.sort(([k1, d1], [k2, d2]) => d1.localeCompare(d2) || k1.localeCompare(k2));
  for (const [key, div] of cells) {
    const ma = modeOf(a.reference_modes, key, div);
    const mb = modeOf(b.reference_modes, key, div);
    if (ma !== mb) lines.push(`${div} ${key} : ${MODE_LABEL[ma] ?? ma} → ${MODE_LABEL[mb] ?? mb}`);
  }

  const sa = a.score_overrides ?? {};
  const sb = b.score_overrides ?? {};
  const scoreIds = [...new Set([...Object.keys(sa), ...Object.keys(sb)])].map(Number).sort((x, y) => x - y);
  const fmt = (v: number | null | undefined) => (v == null ? "auto" : formatScore(v));
  for (const id of scoreIds) {
    const va = sa[String(id)] ?? null;
    const vb = sb[String(id)] ?? null;
    if (va !== vb) lines.push(`${name(id)} : ${fmt(va)} → ${fmt(vb)}`);
  }
  return lines;
}

/**
 * Réglages propres à appliquer dans l'écran Équipe pour reproduire l'évaluation
 * d'un scénario. `evaluate` FUSIONNE ces réglages avec les réglages partagés, alors
 * qu'un scénario les REMPLACE : on rend donc explicite tout ce qu'il ne contient pas
 * (CSNPA sur les cases partagées en auto, score auto pour les ajustements partagés,
 * règles par défaut). Une clé absente du payload garde les réglages partagés.
 */
export function scenarioToSettings(
  payload: Payload,
  cells: FcReferenceCell[],
  skaters: FcSkater[],
): FcSettingsOverride {
  const out: FcSettingsOverride = {};
  if (payload.reference_modes) {
    const modes: FcReferenceModes = {};
    for (const [key, byDiv] of Object.entries(payload.reference_modes)) modes[key] = { ...byDiv };
    for (const c of cells) {
      if (c.mode === "auto" && !modes[c.key]?.[c.division]) (modes[c.key] ??= {})[c.division] = "csnpa";
    }
    out.reference_modes = modes;
  }
  if (payload.score_overrides) {
    const scores: Record<string, number | null> = {};
    for (const s of skaters) if (s.score_override != null) scores[String(s.skater_id)] = null;
    for (const [id, v] of Object.entries(payload.score_overrides)) scores[id] = v;
    out.score_overrides = scores;
  }
  if (payload.rules) out.rules = { ...DEFAULT_RULES, ...payload.rules };
  return out;
}
