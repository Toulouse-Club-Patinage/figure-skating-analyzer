import { useRef, useState } from "react";
import { useMutation, useQueries, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, type FcScenario, type FcScenarioSummary } from "../../api/client";
import { FC_DIVISIONS, formatScore } from "./referenceModes";
import { diffScenarios } from "./scenarioDiff";
import { scenarioUrl } from "./scenarioLink";
import { applyScenario, type FcWorkspace } from "./workspace";

const chip =
  "text-[11px] font-semibold px-2 py-0.5 rounded-md bg-surface-container-high text-on-surface-variant hover:text-on-surface disabled:opacity-50";

function formatDate(iso: string | null): string {
  if (!iso) return "";
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? "" : d.toLocaleDateString("fr-FR");
}

function signed(v: number): string {
  if (Math.abs(v) < 0.005) return "±0,00";
  return `${v > 0 ? "+" : "−"}${formatScore(Math.abs(v))}`;
}

function StateTag({ errors }: { errors: number }) {
  return errors === 0 ? (
    <span className="text-[10.5px] px-1.5 py-0.5 rounded bg-secondary-container text-on-secondary-container">
      conforme
    </span>
  ) : (
    <span className="text-[10.5px] px-1.5 py-0.5 rounded bg-error-container text-error whitespace-nowrap">
      {errors} erreur{errors > 1 ? "s" : ""}
    </span>
  );
}

function DiffCard({ a, b }: { a: FcScenario; b: FcScenario }) {
  const names: Record<number, string> = { ...a.evaluation.names, ...b.evaluation.names };
  const lines = diffScenarios(a.payload, b.payload, names);
  return (
    <div className="bg-surface-container-lowest rounded-2xl p-4 text-xs space-y-1">
      <p className="font-bold text-on-surface">
        Différences : « {a.name} » → « {b.name} »
      </p>
      <p className="text-on-surface-variant">
        Total <span className="font-mono">{formatScore(a.evaluation.total)}</span> →{" "}
        <span className="font-mono">{formatScore(b.evaluation.total)}</span> (
        <span className="font-mono">{signed(b.evaluation.total - a.evaluation.total)}</span>)
      </p>
      {lines.length === 0 ? (
        <p className="text-on-surface-variant">Aucune différence de composition, de référence ni de score.</p>
      ) : (
        <ul className="space-y-0.5 text-on-surface">
          {lines.map((l, i) => (
            <li key={i}>• {l}</li>
          ))}
        </ul>
      )}
    </div>
  );
}

export default function ScenariosTab({ workspace }: { workspace: FcWorkspace }) {
  const { season, canWrite, dirty } = workspace;
  const qc = useQueryClient();
  const listKey = ["fc-scenarios", season];
  const { data: scenarios = [], isLoading, error } = useQuery({
    queryKey: listKey,
    queryFn: () => api.franceClubs.scenarios.list(season),
  });

  const [checked, setChecked] = useState<number[]>([]);
  const [renaming, setRenaming] = useState<{ id: number; name: string } | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  // Une réponse arrivée après un changement de saison est ignorée.
  const seasonRef = useRef(season);
  seasonRef.current = season;

  const visibleChecked = checked.filter((id) => scenarios.some((s) => s.id === id));
  const details = useQueries({
    queries: visibleChecked.map((id) => ({
      queryKey: ["fc-scenario", season, id],
      queryFn: () => api.franceClubs.scenarios.get(season, id),
    })),
  });

  const toggle = (id: number) =>
    setChecked((c) => (c.includes(id) ? c.filter((x) => x !== id) : [...c, id].slice(-2)));

  const refresh = (id?: number) => {
    qc.invalidateQueries({ queryKey: listKey });
    if (id != null) qc.invalidateQueries({ queryKey: ["fc-scenario", season, id] });
  };

  const [copied, setCopied] = useState<number | null>(null);
  const copyLink = async (id: number) => {
    const url = scenarioUrl(window.location.origin, season, id);
    try {
      await navigator.clipboard.writeText(url);
      setCopied(id);
      window.setTimeout(() => setCopied((c) => (c === id ? null : c)), 2000);
    } catch {
      // Presse-papiers indisponible (contexte non sécurisé) : lien affiché à copier.
      window.prompt("Lien du scénario :", url);
    }
  };

  const open = useMutation({
    mutationFn: (v: { season: string; id: number }) => api.franceClubs.scenarios.get(v.season, v.id),
    onSuccess: (scenario, v) => {
      if (v.season !== seasonRef.current) return;
      applyScenario(workspace, scenario);
    },
  });
  const rename = useMutation({
    mutationFn: ({ id, name }: { id: number; name: string }) => api.franceClubs.scenarios.update(season, id, { name }),
    onSuccess: (sc) => {
      setRenaming(null);
      refresh(sc.id);
      if (workspace.openScenario?.id === sc.id) workspace.setOpenScenario({ id: sc.id, name: sc.name });
    },
  });
  const remove = useMutation({
    mutationFn: (id: number) => api.franceClubs.scenarios.remove(season, id),
    onSuccess: (_r, id) => {
      setChecked((c) => c.filter((x) => x !== id));
      if (workspace.openScenario?.id === id) workspace.setOpenScenario(null);
      qc.removeQueries({ queryKey: ["fc-scenario", season, id] });
      refresh();
    },
  });
  const apply = useMutation({
    mutationFn: (id: number) => api.franceClubs.scenarios.apply(season, id),
    onSuccess: () => {
      setMessage("Bascules et scores ajustés du scénario appliqués aux réglages partagés.");
      qc.invalidateQueries({ queryKey: ["fc-references", season] });
      qc.invalidateQueries({ queryKey: ["fc-skaters", season] });
      qc.invalidateQueries({ queryKey: ["fc-rules", season] });
      refresh();
    },
  });

  /** Efface les messages et erreurs de l'action précédente. */
  const resetMessages = () => {
    setMessage(null);
    for (const m of [open, rename, remove, apply]) m.reset();
  };
  const onOpen = async (s: FcScenarioSummary) => {
    if (dirty && !(await workspace.confirmUnsaved())) return;
    resetMessages();
    open.mutate({ season, id: s.id });
  };
  const onRemove = (s: FcScenarioSummary) => {
    if (!window.confirm(`Supprimer le scénario « ${s.name} » ?`)) return;
    resetMessages();
    remove.mutate(s.id);
  };
  const onApply = (s: FcScenarioSummary) => {
    if (
      window.confirm(
        `Appliquer aux réglages partagés les bascules de références et les scores ajustés du scénario « ${s.name} » ? ` +
          "Les réglages actuels seront remplacés pour tous les utilisateurs.",
      )
    ) {
      resetMessages();
      apply.mutate(s.id);
    }
  };

  if (isLoading) return <p className="text-sm text-on-surface-variant">Chargement…</p>;
  if (error) return <p className="text-sm text-error">Impossible de charger les scénarios : {String(error)}</p>;

  const [da, db] = details.map((q) => q.data);
  const mutationError = [open, rename, remove, apply].find((m) => m.isError)?.error;

  return (
    <div className="space-y-4">
      <p className="text-xs text-on-surface-variant">
        Un scénario = une composition + des bascules de références + des scores ajustés, enregistrés depuis
        l'onglet Équipe. Cochez-en deux pour les comparer.
      </p>
      {message && <p className="text-xs text-on-surface">{message}</p>}
      {mutationError && <p className="text-xs text-error">{String(mutationError)}</p>}

      {scenarios.length === 0 ? (
        <div className="bg-surface-container-low rounded-2xl p-8 text-center text-sm text-on-surface-variant">
          Aucun scénario pour cette saison. Composez une équipe dans l'onglet Équipe puis « Enregistrer le
          scénario… ».
        </div>
      ) : (
        <div className="bg-surface-container-lowest rounded-2xl overflow-x-auto">
          <table className="w-full text-xs">
            <thead>
              <tr className="bg-surface-container-low text-on-surface-variant text-left">
                <th className="px-3 py-2 w-8" />
                <th className="px-3 py-2 font-semibold">Scénario</th>
                <th className="px-3 py-2 font-semibold">Auteur</th>
                <th className="px-3 py-2 font-semibold text-right">Total</th>
                {FC_DIVISIONS.map((d) => (
                  <th key={d} className="px-3 py-2 font-semibold text-right">
                    {d}
                  </th>
                ))}
                <th className="px-3 py-2 font-semibold">État</th>
                <th className="px-3 py-2" />
              </tr>
            </thead>
            <tbody>
              {scenarios.map((s, i) => (
                <tr key={s.id} className={i % 2 ? "bg-surface-container-low/40" : undefined}>
                  <td className="px-3 py-2">
                    <input
                      type="checkbox"
                      checked={visibleChecked.includes(s.id)}
                      onChange={() => toggle(s.id)}
                      aria-label={`Comparer ${s.name}`}
                      className="rounded accent-primary"
                    />
                  </td>
                  <td className="px-3 py-2 text-on-surface">
                    {renaming?.id === s.id ? (
                      <form
                        className="flex gap-1.5"
                        onSubmit={(e) => {
                          e.preventDefault();
                          if (renaming.name.trim()) {
                            resetMessages();
                            rename.mutate({ id: s.id, name: renaming.name.trim() });
                          }
                        }}
                      >
                        <input
                          autoFocus
                          value={renaming.name}
                          maxLength={200}
                          onChange={(e) => setRenaming({ id: s.id, name: e.target.value })}
                          className="bg-surface-container-lowest rounded-md px-1.5 py-1 text-xs ring-1 ring-inset ring-outline-variant focus:outline-none focus:ring-2 focus:ring-primary"
                        />
                        <button type="submit" className={chip} disabled={!renaming.name.trim() || rename.isPending}>
                          OK
                        </button>
                        <button type="button" className={chip} onClick={() => setRenaming(null)}>
                          Annuler
                        </button>
                      </form>
                    ) : (
                      <>
                        {s.name}
                        {s.updated_at && (
                          <span className="ml-2 text-[10.5px] text-on-surface-variant">{formatDate(s.updated_at)}</span>
                        )}
                      </>
                    )}
                  </td>
                  <td className="px-3 py-2 text-on-surface-variant">{s.created_by_name ?? "—"}</td>
                  <td className="px-3 py-2 font-mono text-right font-semibold">{formatScore(s.total)}</td>
                  {FC_DIVISIONS.map((d) => (
                    <td key={d} className="px-3 py-2 font-mono text-right">
                      {formatScore(s.divisions[d] ?? 0)}
                    </td>
                  ))}
                  <td className="px-3 py-2">
                    <StateTag errors={s.errors} />
                  </td>
                  <td className="px-3 py-2">
                    <div className="flex flex-wrap justify-end gap-1">
                      <button type="button" className={chip} disabled={open.isPending} onClick={() => onOpen(s)}>
                        Ouvrir
                      </button>
                      <button
                        type="button"
                        className={chip}
                        title="Lien vers ce scénario (connexion requise, mêmes droits)"
                        onClick={() => copyLink(s.id)}
                      >
                        {copied === s.id ? "Lien copié ✓" : "Copier le lien"}
                      </button>
                      {canWrite && (
                        <>
                          <button type="button" className={chip} onClick={() => setRenaming({ id: s.id, name: s.name })}>
                            Renommer
                          </button>
                          <button type="button" className={chip} disabled={apply.isPending} onClick={() => onApply(s)}>
                            Appliquer aux réglages
                          </button>
                          <button
                            type="button"
                            className={`${chip} text-error`}
                            disabled={remove.isPending}
                            onClick={() => onRemove(s)}
                          >
                            Supprimer
                          </button>
                        </>
                      )}
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {visibleChecked.length === 2 &&
        (da && db ? (
          <DiffCard a={da} b={db} />
        ) : details.some((q) => q.isError) ? (
          <p className="text-xs text-error">Impossible de charger les scénarios à comparer.</p>
        ) : (
          <p className="text-xs text-on-surface-variant">Comparaison en cours…</p>
        ))}
      {visibleChecked.length === 1 && (
        <p className="text-xs text-on-surface-variant">Cochez un second scénario pour voir les différences.</p>
      )}
    </div>
  );
}
