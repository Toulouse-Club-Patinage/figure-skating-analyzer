import type {
  FcEntry,
  FcEntryResult,
  FcReferenceCell,
  FcReferenceModes,
  FcRole,
  FcRules,
  FcScenarioPayload,
  FcSettingsOverride,
  FcSkater,
  FcSubstitutes,
  FcViolation,
} from "../../api/client";
import { FC_DIVISIONS } from "./referenceModes";
import { FC_AGES } from "./sliderBounds";

/*
 * Composition en cours de l'onglet Équipe : fonctions pures, sans mutation.
 * Une entrée est désignée par (patineur, division) : un patineur n'a qu'une
 * place par division (sinon le validateur signale le doublon).
 */

const same = (e: FcEntry, skaterId: number, division: string) =>
  e.skater_id === skaterId && e.division === division;

/** Faux si le patineur figure déjà dans la division cible (un seul rôle par division). */
export function canMoveTo(c: FcEntry[], skaterId: number, to: string): boolean {
  return !c.some((e) => same(e, skaterId, to));
}

/** Déplacement refusé (copie identique) si le patineur figure déjà dans la division cible. */
export function moveToDivision(c: FcEntry[], skaterId: number, from: string, to: string): FcEntry[] {
  if (from !== to && !canMoveTo(c, skaterId, to)) return c.map((e) => ({ ...e }));
  return c.map((e) => (same(e, skaterId, from) ? { ...e, division: to } : { ...e }));
}

export function setRole(c: FcEntry[], skaterId: number, division: string, role: FcRole): FcEntry[] {
  return c.map((e) => (same(e, skaterId, division) ? { ...e, role } : { ...e }));
}

export function setAgeCategory(c: FcEntry[], skaterId: number, division: string, age: string): FcEntry[] {
  return c.map((e) => (same(e, skaterId, division) ? { ...e, age_category: age } : { ...e }));
}

export function removeEntry(c: FcEntry[], skaterId: number, division: string): FcEntry[] {
  return c.filter((e) => !same(e, skaterId, division)).map((e) => ({ ...e }));
}

export function addEntry(c: FcEntry[], e: FcEntry): FcEntry[] {
  return [...c.map((x) => ({ ...x })), { ...e }];
}

/**
 * Divisions supérieures où un titulaire peut aussi être remplaçant (coulissage vers le
 * haut seulement : D1 > D2 > D3), parmi ses divisions autorisées et hors celles où il figure.
 */
export function substituteTargets(c: FcEntry[], e: FcEntry, allowed: string[]): string[] {
  if (e.role !== "titular") return [];
  const divisions: readonly string[] = FC_DIVISIONS;
  const rank = divisions.indexOf(e.division);
  return divisions.filter(
    (d, i) => i < rank && allowed.includes(d) && canMoveTo(c, e.skater_id, d),
  );
}

/** Ajoute le titulaire `e` comme remplaçant en `division` (sa place de titulaire est gardée). */
export function addSubstitute(c: FcEntry[], e: FcEntry, division: string): FcEntry[] {
  return addEntry(c, { ...e, division, role: "substitute" });
}

export function entryKey(e: FcEntry): string {
  return `${e.skater_id}|${e.division}|${e.age_category}|${e.gender}|${e.role}`;
}

/** Vrai si les deux compositions diffèrent (comparaison indépendante de l'ordre). */
export function isDirty(c: FcEntry[], saved: FcEntry[]): boolean {
  if (c.length !== saved.length) return true;
  const a = c.map(entryKey).sort();
  const b = saved.map(entryKey).sort();
  return a.some((k, i) => k !== b[i]);
}

/** Catégorie de surclassement (une au-dessus, au plus) ; null pour un senior ou une catégorie inconnue. */
export function upgradeTarget(age: string | null): string | null {
  const i = age ? (FC_AGES as readonly string[]).indexOf(age) : -1;
  return i >= 0 && i + 1 < FC_AGES.length ? FC_AGES[i + 1] : null;
}

/** Interrupteur de surclassement : catégorie naturelle ↔ catégorie au-dessus. */
export function setUpgraded(
  c: FcEntry[],
  skaterId: number,
  division: string,
  natural: string,
  on: boolean,
): FcEntry[] {
  const target = on ? upgradeTarget(natural) : natural;
  return target ? setAgeCategory(c, skaterId, division, target) : [...c];
}

/** Patineurs hors composition : inclus disponibles d'un côté, exclus de l'autre. */
export function splitOutside(
  skaters: FcSkater[],
  c: FcEntry[],
): { available: FcSkater[]; excluded: FcSkater[] } {
  const placed = new Set(c.map((e) => e.skater_id));
  const free = skaters.filter((s) => !placed.has(s.skater_id));
  return { available: free.filter((s) => s.included), excluded: free.filter((s) => !s.included) };
}

/** Remplace les remplaçants des divisions proposées par la proposition ; le reste est conservé. */
export function applySubstitutes(c: FcEntry[], subs: FcSubstitutes): FcEntry[] {
  const divisions = new Set(Object.keys(subs));
  const kept = c.filter((e) => !(e.role === "substitute" && divisions.has(e.division))).map((e) => ({ ...e }));
  const added: FcEntry[] = [];
  for (const [division, { proposals }] of Object.entries(subs)) {
    for (const p of proposals) {
      added.push({
        skater_id: p.skater_id,
        division,
        age_category: p.age_category,
        gender: p.gender,
        role: "substitute",
      });
    }
  }
  return [...kept, ...added];
}

/** Résultat (points, référence) d'une entrée précise de la composition. */
export function entryResult(
  ev: { entries: FcEntryResult[] } | undefined,
  e: FcEntry,
): FcEntryResult | undefined {
  const key = entryKey(e);
  return ev?.entries.find((r) => entryKey(r.entry) === key);
}

/**
 * Violations qui citent cette carte : même patineur (même division ou toutes divisions),
 * ou violation de catégorie sans patineur (ex. plus de 2 titulaires) visant la catégorie
 * de ce titulaire dans sa division.
 */
export function violationsFor(violations: FcViolation[], e: FcEntry): FcViolation[] {
  const category = `${e.age_category} ${e.gender}`;
  return violations.filter((v) =>
    v.skater_id != null
      ? v.skater_id === e.skater_id && (v.division == null || v.division === e.division)
      : e.role === "titular" && v.division === e.division && v.category === category,
  );
}

/** Règles effectives : règles partagées + règles propres à la composition ouverte. */
export function mergeRules(shared: FcRules, own: Partial<FcRules> | undefined): FcRules {
  return { ...shared, ...(own ?? {}) };
}

/**
 * Instantané à enregistrer : un scénario s'évalue seul (bascule absente = CSNPA,
 * score absent = auto, règle absente = défaut), on y met donc les bascules,
 * ajustements et règles EFFECTIFS (partagés + réglages propres en cours).
 */
export function effectivePayload(
  composition: FcEntry[],
  cells: FcReferenceCell[],
  skaters: FcSkater[],
  sharedRules: FcRules,
  settings: FcSettingsOverride,
): FcScenarioPayload {
  const modes: FcReferenceModes = {};
  const setMode = (key: string, division: string, mode: string) => {
    if (mode === "auto") (modes[key] ??= {})[division] = "auto";
    else if (modes[key]) {
      delete modes[key][division];
      if (Object.keys(modes[key]).length === 0) delete modes[key];
    }
  };
  for (const c of cells) if (c.mode === "auto") setMode(c.key, c.division, "auto");
  for (const [key, byDiv] of Object.entries(settings.reference_modes ?? {})) {
    for (const [division, mode] of Object.entries(byDiv)) setMode(key, division, mode);
  }

  const scores: Record<string, number | null> = {};
  for (const s of skaters) if (s.score_override != null) scores[String(s.skater_id)] = s.score_override;
  for (const [id, value] of Object.entries(settings.score_overrides ?? {})) {
    if (value == null) delete scores[id];
    else scores[id] = value;
  }

  return {
    composition: composition.map((e) => ({ ...e })),
    reference_modes: modes,
    score_overrides: scores,
    rules: mergeRules(sharedRules, settings.rules),
  };
}
