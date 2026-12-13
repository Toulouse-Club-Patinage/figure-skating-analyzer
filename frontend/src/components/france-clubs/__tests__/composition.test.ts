import { describe, expect, it } from "vitest";
import type { FcEntry, FcReferenceCell, FcSkater, FcSubstitutes, FcViolation } from "../../../api/client";
import {
  addEntry,
  addSubstitute,
  substituteTargets,
  applySubstitutes,
  canMoveTo,
  effectivePayload,
  entryResult,
  isDirty,
  moveToDivision,
  removeEntry,
  setAgeCategory,
  setRole,
  setUpgraded,
  splitOutside,
  upgradeTarget,
  violationsFor,
} from "../composition";

const alice: FcEntry = { skater_id: 1, division: "D1", age_category: "Novice", gender: "F", role: "titular" };
const bruno: FcEntry = { skater_id: 2, division: "D2", age_category: "Minime", gender: "H", role: "titular" };
const chloe: FcEntry = { skater_id: 3, division: "D2", age_category: "Junior", gender: "F", role: "substitute" };
const base = (): FcEntry[] => [alice, bruno, chloe];

function frozen(): FcEntry[] {
  return Object.freeze(base().map((e) => Object.freeze({ ...e }))) as FcEntry[];
}

describe("moveToDivision", () => {
  it("change la division en conservant rôle, catégorie et sexe", () => {
    const out = moveToDivision(base(), 3, "D2", "D3");
    expect(out.find((e) => e.skater_id === 3)).toEqual({ ...chloe, division: "D3" });
    expect(out).toHaveLength(3);
  });

  it("ne touche pas une autre division du même patineur", () => {
    const c = [...base(), { ...chloe, division: "D1" }];
    const out = moveToDivision(c, 3, "D1", "D3");
    expect(out.filter((e) => e.skater_id === 3).map((e) => e.division).sort()).toEqual(["D2", "D3"]);
  });

  it("refusé si le patineur figure déjà dans la division cible", () => {
    const c = [...base(), { ...chloe, division: "D1" }];
    expect(canMoveTo(c, 3, "D1")).toBe(false);
    expect(canMoveTo(c, 3, "D3")).toBe(true);
    expect(moveToDivision(c, 3, "D2", "D1")).toEqual(c);
  });

  it("même division → copie identique", () => {
    expect(moveToDivision(base(), 1, "D1", "D1")).toEqual(base());
  });
});

describe("setRole / setAgeCategory / removeEntry / addEntry", () => {
  it("setRole ne change que l'entrée visée", () => {
    const out = setRole(base(), 2, "D2", "substitute");
    expect(out[1]).toEqual({ ...bruno, role: "substitute" });
    expect(out[0]).toEqual(alice);
  });

  it("setAgeCategory change la catégorie, pas le sexe", () => {
    const out = setAgeCategory(base(), 2, "D2", "Novice");
    expect(out[1]).toEqual({ ...bruno, age_category: "Novice" });
  });

  it("removeEntry retire l'entrée visée", () => {
    expect(removeEntry(base(), 1, "D1")).toEqual([bruno, chloe]);
  });

  it("removeEntry d'une entrée absente renvoie une copie identique", () => {
    const c = base();
    const out = removeEntry(c, 9, "D1");
    expect(out).toEqual(c);
    expect(out).not.toBe(c);
  });

  it("addEntry ajoute en fin", () => {
    const e: FcEntry = { skater_id: 4, division: "D3", age_category: "Senior", gender: "F", role: "titular" };
    expect(addEntry(base(), e)).toEqual([...base(), e]);
  });

  it("aucune fonction ne mute l'entrée", () => {
    const c = frozen();
    expect(() => {
      moveToDivision(c, 1, "D1", "D2");
      setRole(c, 1, "D1", "substitute");
      setAgeCategory(c, 1, "D1", "Junior");
      removeEntry(c, 1, "D1");
      addEntry(c, { ...alice, skater_id: 5 });
      applySubstitutes(c, {});
    }).not.toThrow();
    expect(c).toEqual(base());
  });
});

describe("isDirty", () => {
  it("faux pour la même composition dans un autre ordre", () => {
    expect(isDirty([chloe, alice, bruno], base())).toBe(false);
  });

  it("vrai si une entrée diffère ou manque", () => {
    expect(isDirty(setRole(base(), 1, "D1", "substitute"), base())).toBe(true);
    expect(isDirty([alice, bruno], base())).toBe(true);
    expect(isDirty([alice, alice, bruno], [alice, bruno, bruno])).toBe(true);
  });
});

describe("surclassement (une catégorie au plus)", () => {
  it("catégorie au-dessus, aucune pour un senior ou une catégorie inconnue", () => {
    expect(upgradeTarget("Minime")).toBe("Novice");
    expect(upgradeTarget("Senior")).toBeNull();
    expect(upgradeTarget(null)).toBeNull();
  });

  it("l'interrupteur passe de la catégorie naturelle à celle au-dessus, et retour", () => {
    const up = setUpgraded(frozen(), 2, "D2", "Minime", true);
    expect(up.find((e) => e.skater_id === 2)?.age_category).toBe("Novice");
    const back = setUpgraded(up, 2, "D2", "Minime", false);
    expect(back.find((e) => e.skater_id === 2)?.age_category).toBe("Minime");
  });

  it("sans catégorie au-dessus : composition inchangée", () => {
    const c = [{ ...chloe, age_category: "Senior" }];
    expect(setUpgraded(c, 3, "D2", "Senior", true)).toEqual(c);
  });
});

describe("applySubstitutes", () => {
  const subs: FcSubstitutes = {
    D2: {
      proposals: [
        { skater_id: 7, age_category: "Minime", gender: "F", titular_elsewhere: null, covers: [] },
        { skater_id: 1, age_category: "Novice", gender: "F", titular_elsewhere: "D1 Novice F", covers: [] },
      ],
      coverage: [],
    },
  };

  it("remplace les remplaçants des divisions proposées, garde les titulaires", () => {
    const out = applySubstitutes(base(), subs);
    expect(out.filter((e) => e.role === "titular")).toEqual([alice, bruno]);
    expect(out.filter((e) => e.role === "substitute")).toEqual([
      { skater_id: 7, division: "D2", age_category: "Minime", gender: "F", role: "substitute" },
      { skater_id: 1, division: "D2", age_category: "Novice", gender: "F", role: "substitute" },
    ]);
  });

  it("garde les remplaçants des divisions absentes de la proposition", () => {
    const d1sub: FcEntry = { ...chloe, division: "D1" };
    const out = applySubstitutes([alice, d1sub], subs);
    expect(out).toContainEqual(d1sub);
  });
});

describe("entryResult / violationsFor", () => {
  const ev = {
    entries: [
      { entry: { ...chloe, division: "D1" }, reference: 40, points: 9.5 },
      { entry: chloe, reference: 40, points: 8.25 },
    ],
  };

  it("retrouve le résultat par entrée complète, pas par patineur seul", () => {
    expect(entryResult(ev, chloe)?.points).toBe(8.25);
    expect(entryResult(ev, { ...chloe, division: "D1" })?.points).toBe(9.5);
    expect(entryResult(ev, alice)).toBeUndefined();
  });

  it("violations d'une carte : même patineur, même division ou sans division", () => {
    const v = (division: string | null, skater_id: number | null): FcViolation => ({
      rule: "x", severity: "error", message: "m", division, category: null, skater_id, book_ref: null,
    });
    const all = [v("D2", 3), v("D1", 3), v(null, 3), v("D2", null), v("D2", 2)];
    expect(violationsFor(all, chloe)).toEqual([v("D2", 3), v(null, 3)]);
  });

  it("violation de catégorie (sans patineur) : titulaires de la catégorie dans la division", () => {
    const cat: FcViolation = {
      rule: "max_par_categorie", severity: "error", message: "3 titulaires", division: "D2",
      category: "Minime H", skater_id: null, book_ref: null,
    };
    expect(violationsFor([cat], bruno)).toEqual([cat]);
    expect(violationsFor([cat], { ...bruno, role: "substitute" })).toEqual([]);
    expect(violationsFor([cat], { ...bruno, division: "D1" })).toEqual([]);
    expect(violationsFor([cat], { ...bruno, age_category: "Novice" })).toEqual([]);
  });
});

describe("effectivePayload", () => {
  const cell = (key: string, division: string, mode: "csnpa" | "auto"): FcReferenceCell => ({
    key, division, csnpa: 40, auto_mean: 41, auto_count: 10, mode, effective: 40, reliable: true,
  });
  const skater = (skater_id: number, score_override: number | null): FcSkater => ({
    skater_id, name: `P${skater_id}`, age_category: "Novice", gender: "F", level: "R", filiere: null,
    allowed_divisions: ["D1", "D2", "D3"], included: true, linked: true, auto_score: 30, auto_label: "",
    score_override, effective_score: score_override ?? 30, overrides: {}, slider_max: 60,
  });
  const cells = [cell("Novices dames", "D2", "auto"), cell("Novices dames", "D3", "csnpa")];
  const skaters = [skater(1, 45), skater(2, null), skater(3, 20)];
  const rules = { engaged_divisions: ["D1", "D2", "D3"], reliability_threshold: 8 };

  it("sans réglages propres : bascules, ajustements et règles partagés", () => {
    expect(effectivePayload(base(), cells, skaters, rules, {})).toEqual({
      composition: base(),
      reference_modes: { "Novices dames": { D2: "auto" } },
      score_overrides: { "1": 45, "3": 20 },
      rules,
    });
  });

  it("les réglages propres l'emportent ; null / csnpa effacent", () => {
    const out = effectivePayload(base(), cells, skaters, rules, {
      reference_modes: { "Novices dames": { D2: "csnpa", D3: "auto" } },
      score_overrides: { "1": null, "2": 12 },
      rules: { reliability_threshold: 5 },
    });
    expect(out.reference_modes).toEqual({ "Novices dames": { D3: "auto" } });
    expect(out.score_overrides).toEqual({ "2": 12, "3": 20 });
    expect(out.rules).toEqual({ ...rules, reliability_threshold: 5 });
  });
});

describe("splitOutside", () => {
  const sk = (skater_id: number, included: boolean) => ({ skater_id, included }) as FcSkater;

  it("inclus non placés d'un côté, exclus non placés de l'autre", () => {
    const skaters = [sk(1, true), sk(4, true), sk(5, false), sk(2, false)];
    const { available, excluded } = splitOutside(skaters, base());
    expect(available.map((s) => s.skater_id)).toEqual([4]);
    expect(excluded.map((s) => s.skater_id)).toEqual([5]);
  });
});


describe("remplaçant dans une division supérieure", () => {
  const d3: FcEntry = { skater_id: 3, division: "D3", age_category: "Novice", gender: "F", role: "titular" };
  const all = ["D1", "D2", "D3"];

  it("propose les seules divisions supérieures autorisées et libres", () => {
    expect(substituteTargets([d3], d3, all)).toEqual(["D1", "D2"]);
    expect(substituteTargets([d3], d3, ["D2", "D3"])).toEqual(["D2"]);
    expect(substituteTargets([alice], alice, all)).toEqual([]); // rien au-dessus de D1
  });

  it("exclut une division où le patineur figure déjà", () => {
    const c = [d3, { ...d3, division: "D2", role: "substitute" as const }];
    expect(substituteTargets(c, d3, all)).toEqual(["D1"]);
  });

  it("un remplaçant n'ouvre pas d'autre place", () => {
    const sub = { ...d3, role: "substitute" as const };
    expect(substituteTargets([sub], sub, all)).toEqual([]);
  });

  it("ajoute une entrée remplaçante en gardant la place de titulaire", () => {
    const out = addSubstitute([d3], d3, "D1");
    expect(out).toEqual([d3, { ...d3, division: "D1", role: "substitute" }]);
  });
});
