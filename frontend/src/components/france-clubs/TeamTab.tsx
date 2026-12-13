import { useEffect, useMemo, useRef, useState, type DragEvent } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  api,
  type FcEntry,
  type FcEvaluateResult,
  type FcScenarioPayload,
  type FcSettingsOverride,
  type FcSkater,
  type FcSkaterUpdate,
  type FcSubstituteProposal,
  type FcViolation,
} from "../../api/client";
import {
  addEntry,
  addSubstitute,
  applySubstitutes,
  canMoveTo,
  effectivePayload,
  entryResult,
  isDirty,
  moveToDivision,
  removeEntry,
  setRole,
  setUpgraded,
  splitOutside,
  substituteTargets,
  upgradeTarget,
  violationsFor,
} from "./composition";
import { FC_DIVISIONS, formatScore } from "./referenceModes";
import { scenarioToSettings } from "./scenarioDiff";
import SkaterEditor from "./SkaterEditor";
import { levelLabel } from "./sliderBounds";
import type { FcWorkspace } from "./workspace";

const MAX_SUBSTITUTES = 6;
const MAX_TITULARS = 18;
const BOOK_REMINDER =
  "Changement de division ou de catégorie possible jusqu'à la parution des horaires prévisionnels, puis uniquement dans la même catégorie jusqu'à 48 h avant le premier jour (Book 4-D-1).";

const btnPrimary =
  "text-xs font-semibold px-3 py-1.5 rounded-lg bg-primary text-on-primary hover:opacity-90 disabled:opacity-50";
const btnSecondary =
  "text-xs font-semibold px-3 py-1.5 rounded-lg bg-surface-container-high text-on-surface hover:bg-surface-container-highest disabled:opacity-50";
const chip =
  "text-[11px] font-semibold px-2 py-0.5 rounded-md bg-surface-container-high text-on-surface-variant hover:text-on-surface disabled:opacity-50";

const DRAG_ENTRY = "application/x-fc-entry";
const DRAG_NEW = "application/x-fc-new";

/** 2.78 → "−2,78" ; 0 → "±0,00". */
function signed(v: number): string {
  if (Math.abs(v) < 0.005) return "±0,00";
  return `${v > 0 ? "+" : "−"}${formatScore(Math.abs(v))}`;
}

function categoryLabel(age: string, gender: string): string {
  return `${age} ${gender}`;
}

function Switch({
  checked,
  disabled,
  onChange,
}: {
  checked: boolean;
  disabled?: boolean;
  onChange: (on: boolean) => void;
}) {
  return (
    <button
      type="button"
      role="switch"
      aria-checked={checked}
      disabled={disabled}
      onClick={() => onChange(!checked)}
      className={`relative w-7 h-4 rounded-full shrink-0 transition-colors ${
        checked ? "bg-primary" : "bg-outline-variant"
      } ${disabled ? "opacity-50 cursor-not-allowed" : "cursor-pointer"}`}
    >
      <span
        className={`absolute top-0.5 w-3 h-3 rounded-full bg-white transition-all ${checked ? "left-3.5" : "left-0.5"}`}
      />
    </button>
  );
}

interface CardProps {
  entry: FcEntry;
  skater: FcSkater | undefined;
  name: (id: number) => string;
  points: number | null | undefined;
  violations: FcViolation[];
  proposal: FcSubstituteProposal | undefined;
  canWrite: boolean;
  menuOpen: boolean;
  onToggleMenu: () => void;
  scenarioOpen: boolean;
  onUpdateSkater: (data: FcSkaterUpdate) => Promise<unknown>;
  onChange: (next: FcEntry[] | ((c: FcEntry[]) => FcEntry[])) => void;
  onMove: (to: string) => void;
  canMoveTo: (to: string) => boolean;
  composition: FcEntry[];
}

function EntryCard({
  entry,
  skater,
  name,
  points,
  violations,
  proposal,
  canWrite,
  menuOpen,
  onToggleMenu,
  scenarioOpen,
  onUpdateSkater,
  onChange,
  onMove,
  canMoveTo,
  composition,
}: CardProps) {
  const bad = violations.some((v) => v.severity === "error");
  const warn = !bad && violations.length > 0;
  const isSub = entry.role === "substitute";
  // Place de titulaire dans une autre division, lue dans la composition en cours
  // (proposition automatique ou ajout manuel).
  const titularElsewhere = isSub
    ? composition.find(
        (x) => x.skater_id === entry.skater_id && x.role === "titular" && x.division !== entry.division,
      )
    : undefined;
  const natural = skater?.age_category ?? null;
  const upgraded = natural != null && natural !== entry.age_category;
  const target = upgradeTarget(natural);

  let subtitle: string;
  if (isSub) {
    const covers = (proposal?.covers ?? [])
      .map((c) => `${name(c.titular_id).split(" ")[0]} (${formatScore(c.points)})`)
      .join(", ");
    subtitle = `engagé·e ${categoryLabel(entry.age_category, entry.gender)}${covers ? ` · couvre ${covers}` : ""}`;
  } else {
    subtitle = [
      categoryLabel(entry.age_category, entry.gender),
      skater ? levelLabel(skater.level) : null,
    ]
      .filter(Boolean)
      .join(" · ");
  }

  const onDragStart = (e: DragEvent) => {
    e.dataTransfer.setData(DRAG_ENTRY, JSON.stringify({ skater_id: entry.skater_id, division: entry.division }));
    e.dataTransfer.effectAllowed = "move";
  };

  return (
    <div>
      <button
        type="button"
        draggable={canWrite}
        onDragStart={canWrite ? onDragStart : undefined}
        onClick={onToggleMenu}
        title={violations.map((v) => v.message).join("\n") || undefined}
        className={`w-full text-left flex justify-between gap-2 text-xs px-2.5 py-1.5 rounded-lg transition-colors ${
          bad
            ? "bg-error-container text-on-error-container"
            : warn
              ? "bg-tertiary-container/60 text-on-surface"
              : "bg-surface-container-low text-on-surface hover:bg-surface-container"
        } ${canWrite ? "cursor-grab" : "cursor-pointer"}`}
      >
        <span className="min-w-0">
          <span className="block truncate">
            {upgraded && (
              <span
                className="mr-1 font-bold text-primary"
                title={`Surclassé·e (catégorie d'âge : ${natural})`}
                aria-label="surclassé·e"
              >
                ↑
              </span>
            )}
            {name(entry.skater_id)}
            {skater && !skater.linked && (
              <span className="ml-1 text-[10px] text-error" title="Le Book exige un classement au French Ranking">
                non rapproché
              </span>
            )}
            {(bad || warn) && <span className="ml-1">⚠</span>}
          </span>
          <small className="block text-[10.5px] text-on-surface-variant truncate">{subtitle}</small>
        </span>
        {isSub ? (
          titularElsewhere ? (
            <span
              className="text-[11px] text-on-surface-variant whitespace-nowrap"
              title={`Coulissage : titulaire en ${titularElsewhere.division} ${titularElsewhere.age_category} ${titularElsewhere.gender}`}
            >
              {titularElsewhere.division} ↔
            </span>
          ) : (
            <span />
          )
        ) : (
          <span className="font-mono text-right whitespace-nowrap">{formatScore(points)}</span>
        )}
      </button>
      {menuOpen && (
        <div className="mt-1 mb-2 p-2 rounded-lg bg-surface-container-highest text-xs space-y-2">
          {violations.map((v, i) => (
            <p key={i} className={v.severity === "error" ? "text-error" : "text-on-surface-variant"}>
              {v.message}
            </p>
          ))}
          {skater && (
            <SkaterEditor
              skater={skater}
              canWrite={canWrite}
              scenarioOpen={scenarioOpen}
              onUpdate={onUpdateSkater}
            />
          )}
          {natural && (target || upgraded) && (
            <label className="flex items-center gap-2">
              <Switch
                checked={upgraded}
                disabled={!canWrite}
                onChange={(on) =>
                  onChange((c) => setUpgraded(c, entry.skater_id, entry.division, natural, on))
                }
              />
              Surclasser ({natural} → {upgraded ? entry.age_category : target})
            </label>
          )}
          {canWrite && (
            <div className="flex flex-wrap gap-1.5">
              <button
                type="button"
                className={chip}
                onClick={() =>
                  onChange((c) =>
                    setRole(c, entry.skater_id, entry.division, isSub ? "titular" : "substitute"),
                  )
                }
              >
                {isSub ? "Passer titulaire" : "Passer remplaçant·e"}
              </button>
              {substituteTargets(composition, entry, skater?.allowed_divisions ?? []).map((d) => (
                <button
                  key={`sub-${d}`}
                  type="button"
                  className={chip}
                  title={`Reste titulaire en ${entry.division} et devient remplaçant·e en ${d}`}
                  onClick={() => onChange((c) => addSubstitute(c, entry, d))}
                >
                  + remplaçant·e {d}
                </button>
              ))}
              {FC_DIVISIONS.filter((d) => d !== entry.division).map((d) => (
                <button
                  key={d}
                  type="button"
                  className={chip}
                  disabled={!canMoveTo(d)}
                  title={canMoveTo(d) ? undefined : `Déjà en ${d}`}
                  onClick={() => onMove(d)}
                >
                  → {d}
                </button>
              ))}
              <button
                type="button"
                className={`${chip} text-error`}
                onClick={() => onChange((c) => removeEntry(c, entry.skater_id, entry.division))}
              >
                Retirer
              </button>
            </div>
          )}
        </div>
      )}
    </div>
  );
}

export default function TeamTab({ workspace }: { workspace: FcWorkspace }) {
  const {
    season,
    canWrite,
    composition,
    setComposition,
    scenario,
    setScenario,
    dirty,
    setDirty,
    saved,
    setSaved,
    proposals,
    setProposals,
    openScenario,
    setOpenScenario,
  } = workspace;
  const qc = useQueryClient();

  const skatersQ = useQuery({ queryKey: ["fc-skaters", season], queryFn: () => api.franceClubs.skaters(season) });
  const rulesQ = useQuery({ queryKey: ["fc-rules", season], queryFn: () => api.franceClubs.rules(season) });
  const refsQ = useQuery({ queryKey: ["fc-references", season], queryFn: () => api.franceClubs.references(season) });

  const skaters = useMemo(() => skatersQ.data ?? [], [skatersQ.data]);
  const byId = useMemo(() => new Map(skaters.map((s) => [s.skater_id, s])), [skaters]);
  /*
   * Réglages propres au scénario ouvert, recalculés avec les réglages partagés
   * COURANTS (evaluate fusionne avec eux) ; null tant qu'ils ne sont pas chargés.
   */
  const settings: FcSettingsOverride | null = useMemo(() => {
    if (!scenario) return {};
    if (!refsQ.data || !skatersQ.data) return null;
    return scenarioToSettings(scenario, refsQ.data.cells, skatersQ.data);
  }, [scenario, refsQ.data, skatersQ.data]);
  const ready = settings !== null;
  const sharedLoaded = refsQ.data != null && rulesQ.data != null && skatersQ.data != null;

  // Une réponse arrivée après un changement de saison est ignorée.
  const seasonRef = useRef(season);
  seasonRef.current = season;
  const current = (s: string) => s === seasonRef.current;

  // ── Évaluation à chaque geste : seul le dernier appel compte ──
  const seq = useRef(0);
  const [evaluation, setEvaluation] = useState<FcEvaluateResult | null>(null);
  const [evalError, setEvalError] = useState<string | null>(null);
  const { mutate: runEvaluate, isPending: evaluating } = useMutation({
    mutationFn: async ({ id, body }: { id: number; body: Parameters<typeof api.franceClubs.evaluate>[1] }) => ({
      id,
      result: await api.franceClubs.evaluate(seasonRef.current, body),
    }),
    onSuccess: ({ id, result }) => {
      if (id !== seq.current) return;
      setEvaluation(result);
      setEvalError(null);
    },
    onError: (err, { id }) => {
      if (id === seq.current) setEvalError(String(err));
    },
  });
  useEffect(() => {
    const id = ++seq.current;
    if (settings === null) return; // scénario ouvert : on attend les réglages partagés
    runEvaluate({ id, body: { composition, ...settings } });
  }, [season, composition, settings, skatersQ.dataUpdatedAt, refsQ.dataUpdatedAt, rulesQ.dataUpdatedAt, runEvaluate]);

  const name = (id: number) => byId.get(id)?.name ?? evaluation?.names[String(id)] ?? `Patineur n° ${id}`;

  const change = (next: FcEntry[] | ((c: FcEntry[]) => FcEntry[])) => {
    const value = typeof next === "function" ? next(composition) : next;
    setComposition(value);
    // Lecture seule (reader) : rien à enregistrer, donc pas d'alerte.
    setDirty(canWrite && isDirty(value, saved));
  };

  // ── Actions ──
  const [notice, setNotice] = useState<string | null>(null);
  const optimize = useMutation({
    mutationFn: (v: { season: string; settings: FcSettingsOverride }) =>
      api.franceClubs.optimize(v.season, v.settings),
    onSuccess: (r, v) => {
      if (!current(v.season)) return;
      setComposition(r.composition);
      setSaved(r.composition);
      setProposals(r.substitutes);
      setDirty(false);
      setMenu(null);
      setOpenScenario(null); // nouvelle équipe : plus le scénario ouvert
    },
  });
  const substitutes = useMutation({
    mutationFn: (v: { season: string; composition: FcEntry[]; settings: FcSettingsOverride }) =>
      api.franceClubs.substitutes(v.season, { composition: v.composition, ...v.settings }),
    onSuccess: (subs, v) => {
      if (!current(v.season)) return;
      setProposals(subs);
      change(applySubstitutes(v.composition, subs));
    },
  });
  const [naming, setNaming] = useState(false);
  const [scenarioName, setScenarioName] = useState("");
  const save = useMutation({
    mutationFn: (v: { season: string; name: string; composition: FcEntry[]; payload: FcScenarioPayload }) =>
      api.franceClubs.scenarios.create(v.season, { name: v.name, payload: v.payload }),
    onSuccess: (created, v) => {
      qc.invalidateQueries({ queryKey: ["fc-scenarios", v.season] });
      if (!current(v.season)) return;
      setSaved(v.composition);
      setDirty(false);
      setNaming(false);
      setScenarioName("");
      setOpenScenario({ id: created.id, name: created.name }); // le nouveau scénario est ouvert
    },
  });
  // Enregistrement sur place du scénario ouvert.
  const update = useMutation({
    mutationFn: (v: { season: string; id: number; composition: FcEntry[]; payload: FcScenarioPayload }) =>
      api.franceClubs.scenarios.update(v.season, v.id, { payload: v.payload }),
    onSuccess: (updated, v) => {
      qc.invalidateQueries({ queryKey: ["fc-scenarios", v.season] });
      qc.invalidateQueries({ queryKey: ["fc-scenario", v.season, v.id] });
      if (!current(v.season)) return;
      setSaved(v.composition);
      setDirty(false);
      // Réglages du scénario évalués : on suit l'instantané enregistré.
      if (scenario) setScenario(updated.payload);
    },
  });

  // Réglages partagés d'un patineur (score de référence, fiche, inclusion).
  const updateSkater = useMutation({
    mutationFn: (v: { id: number; data: FcSkaterUpdate }) =>
      api.franceClubs.updateSkater(season, v.id, v.data),
    onSettled: () => qc.invalidateQueries({ queryKey: ["fc-skaters", season] }),
  });
  const onUpdateSkater = (id: number) => (data: FcSkaterUpdate) => {
    updateSkater.reset();
    return updateSkater.mutateAsync({ id, data });
  };

  const resetMessages = () => {
    setNotice(null);
    optimize.reset();
    substitutes.reset();
    save.reset();
  };
  const proposeIdeal = async () => {
    if (!settings || (dirty && !(await workspace.confirmUnsaved()))) return;
    resetMessages();
    optimize.mutate({ season, settings });
  };
  const proposeSubstitutes = () => {
    if (!settings) return;
    resetMessages();
    substitutes.mutate({ season, composition, settings });
  };
  // Enregistrement : seulement réglages partagés chargés (sinon instantané faux).
  const canSave = canWrite && ready && sharedLoaded && composition.length > 0;
  const saveScenario = (scenarioName: string) => {
    if (!canSave || !settings) return;
    resetMessages();
    save.mutate({
      season,
      name: scenarioName,
      composition,
      payload: effectivePayload(composition, refsQ.data!.cells, skatersQ.data!, rulesQ.data!, settings),
    });
  };
  const updateScenario = () => {
    if (!canSave || !settings || !openScenario) return;
    resetMessages();
    update.mutate({
      season,
      id: openScenario.id,
      composition,
      payload: effectivePayload(composition, refsQ.data!.cells, skatersQ.data!, rulesQ.data!, settings),
    });
  };
  /** Déplacement, refusé avec un message si le patineur est déjà dans la division cible. */
  const move = (skaterId: number, from: string, to: string) => {
    if (from === to) return;
    if (!canMoveTo(composition, skaterId, to)) {
      setNotice(`${name(skaterId)} figure déjà en ${to} : déplacement impossible.`);
      return;
    }
    setNotice(null);
    change(moveToDivision(composition, skaterId, from, to));
  };

  // ── Glisser-déposer ──
  const [dropTarget, setDropTarget] = useState<string | null>(null);
  const [menu, setMenu] = useState<string | null>(null);
  const onDrop = (division: string) => (e: DragEvent) => {
    e.preventDefault();
    setDropTarget(null);
    if (!canWrite) return;
    const moved = e.dataTransfer.getData(DRAG_ENTRY);
    if (moved) {
      const { skater_id, division: from } = JSON.parse(moved) as { skater_id: number; division: string };
      move(skater_id, from, division);
      return;
    }
    const added = Number(e.dataTransfer.getData(DRAG_NEW));
    const s = byId.get(added);
    if (s?.age_category && s.gender) {
      change(
        addEntry(composition, {
          skater_id: s.skater_id,
          division,
          age_category: s.age_category,
          gender: s.gender,
          role: "titular",
        }),
      );
    }
  };

  const addToDivision = (s: FcSkater, division: string) => {
    if (!s.age_category || !s.gender) return;
    change(
      addEntry(composition, {
        skater_id: s.skater_id,
        division,
        age_category: s.age_category,
        gender: s.gender,
        role: "titular",
      }),
    );
  };

  const { available: outside, excluded } = splitOutside(skaters, composition);
  const violations = evaluation?.violations ?? [];
  const errors = violations.filter((v) => v.severity === "error");
  const warnings = violations.filter((v) => v.severity === "warning");
  const titulars = composition.filter((e) => e.role === "titular").length;
  const hasOwnSettings = scenario !== null;
  const loadErrors = [
    skatersQ.error && `Impossible de charger les patineurs : ${String(skatersQ.error)}`,
    refsQ.error && `Impossible de charger les références : ${String(refsQ.error)}`,
    rulesQ.error && `Impossible de charger les règles : ${String(rulesQ.error)}`,
  ].filter(Boolean) as string[];
  // Résultat périmé (évaluation en échec ou en attente des réglages) : grisé.
  const stale = evalError != null || !ready;

  if (skatersQ.error) {
    return <p className="text-sm text-error">{loadErrors[0]}</p>;
  }

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-2">
          <button type="button" className={btnPrimary} disabled={optimize.isPending || !ready} onClick={proposeIdeal}>
            ✦ {optimize.isPending ? "Calcul en cours…" : "Proposer l'équipe idéale"}
          </button>
          <button
            type="button"
            className={btnSecondary}
            disabled={substitutes.isPending || titulars === 0 || !ready}
            onClick={proposeSubstitutes}
          >
            {substitutes.isPending ? "Calcul en cours…" : "Proposer les remplaçants"}
          </button>
          {!canWrite ? null : naming ? (
            <form
              className="flex items-center gap-2"
              onSubmit={(e) => {
                e.preventDefault();
                if (scenarioName.trim()) saveScenario(scenarioName.trim());
              }}
            >
              <input
                autoFocus
                value={scenarioName}
                onChange={(e) => setScenarioName(e.target.value)}
                placeholder="Nom du scénario"
                maxLength={200}
                className="bg-surface-container-lowest rounded-lg px-2 py-1.5 text-xs ring-1 ring-inset ring-outline-variant focus:outline-none focus:ring-2 focus:ring-primary"
              />
              <button type="submit" className={btnPrimary} disabled={!scenarioName.trim() || save.isPending || !canSave}>
                Enregistrer
              </button>
              <button type="button" className={btnSecondary} onClick={() => setNaming(false)}>
                Annuler
              </button>
            </form>
          ) : (
            <>
              {openScenario && (
                <button
                  type="button"
                  className={btnSecondary}
                  disabled={!canSave || update.isPending}
                  title={`Met à jour le scénario « ${openScenario.name} »`}
                  onClick={updateScenario}
                >
                  {update.isPending ? "Enregistrement…" : `Enregistrer « ${openScenario.name} »`}
                </button>
              )}
              <button
                type="button"
                className={btnSecondary}
                disabled={!canSave}
                title={canSave || composition.length === 0 ? undefined : "Réglages partagés en cours de chargement"}
                onClick={() => setNaming(true)}
              >
                {openScenario ? "Enregistrer sous…" : "Enregistrer le scénario…"}
              </button>
            </>
          )}
          {openScenario && !canWrite && (
            <span className="text-xs text-on-surface-variant">Scénario « {openScenario.name} »</span>
          )}
          {dirty && <span className="text-xs text-on-surface-variant">Modifications non enregistrées</span>}
      </div>
      {loadErrors.map((m) => (
        <p key={m} className="text-xs text-error">
          {m}
        </p>
      ))}
      {notice && <p className="text-xs text-error">{notice}</p>}
      {[optimize, substitutes, save, update, updateSkater].map((m, i) =>
        m.isError ? (
          <p key={i} className="text-xs text-error">
            {String(m.error)}
          </p>
        ) : null,
      )}

      {hasOwnSettings && (
        <div className="flex flex-wrap items-center gap-2 text-xs bg-primary-container/40 text-on-surface rounded-lg px-3 py-2">
          Cette composition est évaluée avec les réglages du scénario ouvert (références, scores ajustés, règles),
          pas avec les réglages partagés.
          <button type="button" className={chip} onClick={() => setScenario(null)}>
            Revenir aux réglages partagés
          </button>
        </div>
      )}

      <div
        className={`flex flex-wrap items-baseline gap-x-5 gap-y-1 text-xs text-on-surface-variant ${stale ? "opacity-40" : ""}`}
        title={stale ? "Résultat périmé : l'évaluation n'a pas pu être recalculée" : undefined}
      >
        <span>
          <span className="font-mono text-xl font-bold text-primary">{formatScore(evaluation?.total ?? 0)}</span> pts
        </span>
        {evaluation && (
          <span>
            Optimum : <span className="font-mono">{formatScore(evaluation.optimum_total)}</span> (
            <span className="font-mono">{signed(evaluation.total - evaluation.optimum_total)}</span>)
          </span>
        )}
        {FC_DIVISIONS.map((d) => {
          const t = evaluation?.divisions[d];
          return (
            <span key={d}>
              {d} <span className="font-mono">{formatScore(t?.points ?? 0)}</span> · {t?.titulars ?? 0} pat.
            </span>
          );
        })}
        <span>
          Titulaires{" "}
          <span className="font-mono">
            {titulars}/{MAX_TITULARS}
          </span>
        </span>
        {evaluating && <span className="italic">recalcul…</span>}
      </div>
      {evalError && <p className="text-xs text-error">Évaluation impossible : {evalError}</p>}

      <div className={`grid gap-3 grid-cols-1 md:grid-cols-3 ${stale ? "[&_.font-mono]:opacity-40" : ""}`}>
        {FC_DIVISIONS.map((d) => {
          const entries = composition.filter((e) => e.division === d);
          const tit = entries.filter((e) => e.role === "titular");
          const subs = entries.filter((e) => e.role === "substitute");
          const card = (e: FcEntry) => {
            const key = `${e.skater_id}|${e.division}`;
            const s = byId.get(e.skater_id);
            return (
              <EntryCard
                key={`${key}|${e.role}|${e.age_category}|${e.gender}`}
                entry={e}
                skater={s}
                name={name}
                points={entryResult(evaluation ?? undefined, e)?.points}
                violations={violationsFor(violations, e)}
                proposal={proposals?.[d]?.proposals.find((p) => p.skater_id === e.skater_id)}
                canWrite={canWrite}
                menuOpen={menu === key}
                onToggleMenu={() => setMenu(menu === key ? null : key)}
                scenarioOpen={hasOwnSettings}
                onUpdateSkater={onUpdateSkater(e.skater_id)}
                onChange={change}
                onMove={(to) => move(e.skater_id, e.division, to)}
                canMoveTo={(to) => canMoveTo(composition, e.skater_id, to)}
                composition={composition}
              />
            );
          };
          return (
            <div
              key={d}
              onDragOver={(e) => {
                if (!canWrite) return;
                e.preventDefault();
                setDropTarget(d);
              }}
              onDragLeave={() => setDropTarget((t) => (t === d ? null : t))}
              onDrop={onDrop(d)}
              className={`rounded-2xl p-3 space-y-1.5 transition-colors ${
                dropTarget === d ? "bg-primary-container/50" : "bg-surface-container-lowest"
              }`}
            >
              <h3 className="flex justify-between text-sm font-bold font-headline text-on-surface mb-2">
                {d}
                <span className="font-mono">{formatScore(evaluation?.divisions[d]?.points ?? 0)}</span>
              </h3>
              {tit.length === 0 && <p className="text-xs text-on-surface-variant">Aucun titulaire</p>}
              {tit.map(card)}
              <div className="pt-2 mt-2 bg-surface-container-low/40 rounded-lg -mx-1 px-1 pb-1">
                <p className="text-[10.5px] uppercase tracking-wide text-on-surface-variant my-1">
                  Remplaçants ({subs.length}/{MAX_SUBSTITUTES})
                </p>
                {subs.map(card)}
              </div>
            </div>
          );
        })}
      </div>
      <p className="text-xs text-on-surface-variant">{BOOK_REMINDER}</p>

      {composition.length > 0 &&
        !stale &&
        (errors.length + warnings.length > 0 ? (
          <div className="rounded-xl px-4 py-3 text-xs bg-error-container text-on-error-container space-y-1">
            <p className="font-bold">
              {errors.length} non-conformité{errors.length > 1 ? "s" : ""}
              {warnings.length > 0 && ` · ${warnings.length} avertissement${warnings.length > 1 ? "s" : ""}`}
            </p>
            {[...errors, ...warnings].map((v, i) => (
              <p key={i} className={v.severity === "warning" ? "opacity-80" : undefined}>
                • {v.severity === "warning" ? "Avertissement — " : ""}
                {v.message}
              </p>
            ))}
          </div>
        ) : (
          evaluation && (
            <div className="rounded-xl px-4 py-3 text-xs bg-secondary-container text-on-secondary-container">
              Composition conforme au règlement.
            </div>
          )
        ))}

      <div className="bg-surface-container-low rounded-2xl p-3">
        <h3 className="text-sm font-bold font-headline text-on-surface mb-2">
          Hors équipe <span className="font-normal text-on-surface-variant">({outside.length} inclus non placés)</span>
        </h3>
        {skatersQ.isLoading ? (
          <p className="text-xs text-on-surface-variant">Chargement…</p>
        ) : outside.length === 0 ? (
          <p className="text-xs text-on-surface-variant">Tous les patineurs inclus sont placés.</p>
        ) : (
          <div className="grid gap-1.5 grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 items-start">
            {outside.map((s) => {
              const placeable = s.age_category != null && s.gender != null;
              const key = `out|${s.skater_id}`;
              return (
                <div key={s.skater_id}>
                  <div
                    draggable={canWrite && placeable}
                    onDragStart={(e) => {
                      e.dataTransfer.setData(DRAG_NEW, String(s.skater_id));
                      e.dataTransfer.effectAllowed = "copy";
                    }}
                    className={`flex justify-between items-center gap-2 text-xs px-2.5 py-1.5 rounded-lg bg-surface-container-lowest ${
                      canWrite && placeable ? "cursor-grab" : ""
                    }`}
                  >
                    <button
                      type="button"
                      onClick={() => setMenu(menu === key ? null : key)}
                      className="min-w-0 text-left flex-1"
                    >
                      <span className="block truncate text-on-surface">
                        {s.name}
                        {!s.linked && (
                          <span className="ml-1 text-[10px] text-error" title="Le Book exige un classement au French Ranking">
                            non rapproché
                          </span>
                        )}
                      </span>
                      <small className="block text-[10.5px] text-on-surface-variant">
                        {placeable ? categoryLabel(s.age_category!, s.gender!) : "catégorie à saisir"} ·{" "}
                        {levelLabel(s.level)} · <span className="font-mono">{formatScore(s.effective_score)}</span>
                      </small>
                    </button>
                    {canWrite && placeable && (
                      <span className="flex gap-1">
                        {s.allowed_divisions.map((d) => (
                          <button
                            key={d}
                            type="button"
                            className={chip}
                            title={`Ajouter en ${d}`}
                            onClick={() => addToDivision(s, d)}
                          >
                            + {d}
                          </button>
                        ))}
                      </span>
                    )}
                  </div>
                  {menu === key && (
                    <div className="mt-1 mb-2 p-2 rounded-lg bg-surface-container-highest text-xs space-y-2">
                      <SkaterEditor
                        skater={s}
                        canWrite={canWrite}
                        scenarioOpen={hasOwnSettings}
                        onUpdate={onUpdateSkater(s.skater_id)}
                      />
                      {canWrite && (
                        <button
                          type="button"
                          className={`${chip} text-error`}
                          onClick={() => {
                            setMenu(null);
                            void onUpdateSkater(s.skater_id)({ included: false }).catch(() => undefined);
                          }}
                        >
                          Exclure
                        </button>
                      )}
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        )}
        {excluded.length > 0 && (
          <details className="mt-3 text-xs">
            <summary className="cursor-pointer text-on-surface-variant">Exclus ({excluded.length})</summary>
            <div className="mt-2 flex flex-wrap gap-1.5">
              {excluded.map((s) => (
                <span
                  key={s.skater_id}
                  className="flex items-center gap-1.5 px-2 py-1 rounded-lg bg-surface-container-lowest text-on-surface-variant"
                >
                  {s.name}
                  {canWrite && (
                    <button
                      type="button"
                      className={chip}
                      onClick={() => void onUpdateSkater(s.skater_id)({ included: true }).catch(() => undefined)}
                    >
                      Inclure
                    </button>
                  )}
                </span>
              ))}
            </div>
          </details>
        )}
      </div>
    </div>
  );
}
