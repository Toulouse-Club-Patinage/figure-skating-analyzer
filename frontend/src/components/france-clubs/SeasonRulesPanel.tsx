import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, type FcRules } from "../../api/client";
import { FC_DIVISIONS } from "./referenceModes";
import { parseThreshold, toggleEngaged } from "./seasonRules";

interface Props {
  season: string;
  canWrite: boolean;
}

/**
 * Règles de la saison (divisions engagées, seuil de fiabilité du calcul auto).
 * Un régional peut toujours patiner en D1 et le surclassement limité à une catégorie :
 * ce ne sont pas des réglages. Chaque changement est envoyé aussitôt (seulement le champ modifié) ;
 * en cas d'échec, les valeurs du serveur sont réaffichées avec le message d'erreur.
 */
export default function SeasonRulesPanel({ season, canWrite }: Props) {
  const qc = useQueryClient();
  const { data: rules, error: loadError } = useQuery({
    queryKey: ["fc-rules", season],
    queryFn: () => api.franceClubs.rules(season),
  });

  const [threshold, setThreshold] = useState("");
  const [localError, setLocalError] = useState<string | null>(null);
  useEffect(() => {
    if (rules) setThreshold(String(rules.reliability_threshold));
  }, [rules]);

  const save = useMutation({
    mutationFn: (change: Partial<FcRules>) => api.franceClubs.setRules(season, change),
    onMutate: () => setLocalError(null),
    onSuccess: (fresh) => {
      qc.setQueryData(["fc-rules", season], fresh);
      qc.invalidateQueries({ queryKey: ["fc-rules", season] });
      // Le seuil change les ⚠ ; les règles changent divisions possibles et bornes.
      qc.invalidateQueries({ queryKey: ["fc-references", season] });
      qc.invalidateQueries({ queryKey: ["fc-skaters", season] });
    },
    onError: () => {
      if (rules) setThreshold(String(rules.reliability_threshold));
    },
  });

  if (loadError) {
    return <p className="text-xs text-error">Impossible de charger les règles : {String(loadError)}</p>;
  }
  if (!rules) return null;

  const disabled = !canWrite || save.isPending;

  const commitThreshold = () => {
    const n = parseThreshold(threshold);
    if (n === null) {
      setLocalError("Le seuil de fiabilité doit être un entier supérieur ou égal à 1.");
      setThreshold(String(rules.reliability_threshold));
      return;
    }
    setLocalError(null);
    if (n !== rules.reliability_threshold) save.mutate({ reliability_threshold: n });
  };

  return (
    <div className="bg-surface-container-low rounded-2xl p-4 space-y-3">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h2 className="font-headline font-bold text-on-surface text-sm">Règles de la saison</h2>
        {!canWrite && <span className="text-[11px] text-on-surface-variant">Lecture seule</span>}
      </div>

      <div className="flex flex-wrap gap-x-8 gap-y-3 text-xs text-on-surface">
        <fieldset className="flex items-center gap-3">
          <legend className="sr-only">Divisions engagées</legend>
          <span className="text-on-surface-variant">Divisions engagées</span>
          {FC_DIVISIONS.map((d) => {
            const checked = rules.engaged_divisions.includes(d);
            const last = checked && rules.engaged_divisions.length === 1;
            return (
              <label
                key={d}
                className="flex items-center gap-1"
                title={last ? "Au moins une division doit être engagée" : undefined}
              >
                <input
                  type="checkbox"
                  checked={checked}
                  disabled={disabled || last}
                  onChange={() => {
                    const next = toggleEngaged(rules.engaged_divisions, d);
                    if (next) save.mutate({ engaged_divisions: next });
                  }}
                  className="rounded accent-primary"
                />
                {d}
              </label>
            );
          })}
        </fieldset>

        <label className="flex items-center gap-2">
          <span className="text-on-surface-variant">Seuil de fiabilité du calcul auto</span>
          <input
            type="number"
            min={1}
            step={1}
            inputMode="numeric"
            value={threshold}
            disabled={disabled}
            onChange={(e) => setThreshold(e.target.value)}
            onBlur={commitThreshold}
            onKeyDown={(e) => {
              if (e.key === "Enter") commitThreshold();
            }}
            className="w-16 bg-surface-container-lowest rounded-md px-1.5 py-1 text-xs font-mono text-on-surface focus:outline-none focus:ring-2 focus:ring-primary disabled:opacity-60"
          />
          <span className="text-on-surface-variant">scores</span>
        </label>
      </div>

      {localError && <p className="text-xs text-error">{localError}</p>}
      {save.isError && <p className="text-xs text-error">{String(save.error)}</p>}
    </div>
  );
}
