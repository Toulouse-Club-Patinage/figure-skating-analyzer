import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, type FcGender, type FcLevel, type FcSkater, type FcSkaterUpdate } from "../../api/client";
import ScoreSlider from "./ScoreSlider";
import { FC_AGES, FC_LEVELS, levelLabel } from "./sliderBounds";

interface Props {
  season: string;
  canWrite: boolean;
}

const selectCls =
  "bg-surface-container-lowest rounded-md px-1.5 py-1 text-xs text-on-surface ring-1 ring-inset ring-outline-variant focus:outline-none focus:ring-2 focus:ring-primary disabled:opacity-60";

function SkaterRow({
  s,
  canWrite,
  r3InD1Allowed,
  onUpdate,
}: {
  s: FcSkater;
  canWrite: boolean;
  /** Règle de saison « R3 en D1 » active : l'exception individuelle est inutile. */
  r3InD1Allowed: boolean;
  onUpdate: (data: FcSkaterUpdate) => Promise<unknown>;
}) {
  // L'erreur est affichée par la mutation ; la liste se recharge dans tous les cas.
  const set = (data: FcSkaterUpdate) => {
    onUpdate(data).catch(() => undefined);
  };
  const ov = s.overrides ?? {};
  const ageOverride = ov.age_category_override ?? null;
  const genderOverride = ov.gender_override ?? null;
  const levelOverride = ov.level_override ?? null;
  const ageMissing = s.age_category == null;

  return (
    <tr className="align-middle">
      <td className="px-3 py-2">
        <input
          type="checkbox"
          checked={s.included}
          disabled={!canWrite}
          aria-label={`Inclure ${s.name}`}
          onChange={(e) => set({ included: e.target.checked })}
          className="rounded accent-primary"
        />
      </td>
      <td className="px-3 py-2 text-on-surface">
        <span className="mr-2">{s.name}</span>
        {!s.linked && (
          <span
            className="text-[10.5px] px-1.5 py-0.5 rounded bg-error-container text-error whitespace-nowrap"
            title="Le Book exige un classement au French Ranking"
          >
            non rapproché
          </span>
        )}
      </td>
      <td className="px-3 py-2 whitespace-nowrap">
        <select
          value={ageOverride ?? ""}
          disabled={!canWrite}
          aria-label="Catégorie France Clubs"
          onChange={(e) => set({ age_category_override: e.target.value || null })}
          className={`${selectCls} ${ageMissing ? "bg-error-container text-error" : ""}`}
        >
          <option value="">
            {ageMissing ? "? à saisir" : ageOverride ? "Auto" : `Auto · ${s.age_category}`}
          </option>
          {FC_AGES.map((a) => (
            <option key={a} value={a}>
              {a}
            </option>
          ))}
        </select>{" "}
        <select
          value={genderOverride ?? ""}
          disabled={!canWrite}
          aria-label="Sexe"
          onChange={(e) => set({ gender_override: (e.target.value || null) as FcGender | null })}
          className={`${selectCls} ${s.gender == null ? "bg-error-container text-error" : ""}`}
        >
          <option value="">
            {s.gender == null ? "? à saisir" : genderOverride ? "Auto" : `Auto · ${s.gender}`}
          </option>
          <option value="F">F</option>
          <option value="H">H</option>
        </select>
      </td>
      <td className="px-3 py-2">
        <select
          value={levelOverride ?? ""}
          disabled={!canWrite}
          aria-label="Niveau"
          title={s.filiere ? `Filière French Ranking : ${s.filiere}` : undefined}
          onChange={(e) => set({ level_override: (e.target.value || null) as FcLevel | null })}
          className={`${selectCls} ${s.level == null ? "bg-error-container text-error" : ""}`}
        >
          <option value="">
            {s.level == null ? "? à saisir" : levelOverride ? "Auto" : `Auto · ${levelLabel(s.level)}`}
          </option>
          {FC_LEVELS.map((l) => (
            <option key={l} value={l}>
              {levelLabel(l)}
            </option>
          ))}
        </select>
      </td>
      <td className="px-3 py-2 whitespace-nowrap text-on-surface">
        {s.allowed_divisions.length ? s.allowed_divisions.join(" · ") : "—"}
        {s.level === "R3" && !r3InD1Allowed && (
          <label
            className="ml-2 text-[11px] text-on-surface-variant inline-flex items-center gap-1"
            title="Exception : autoriser ce patineur R3 en D1"
          >
            (+D1
            <input
              type="checkbox"
              checked={!!ov.d1_exception}
              disabled={!canWrite}
              onChange={(e) => set({ d1_exception: e.target.checked })}
              className="rounded accent-primary"
            />
            )
          </label>
        )}
      </td>
      <td className="px-3 py-2">
        <ScoreSlider
          autoScore={s.auto_score}
          autoLabel={s.auto_label}
          override={s.score_override}
          max={s.slider_max}
          disabled={!canWrite}
          onCommit={(v) => onUpdate({ score_override: v })}
        />
      </td>
    </tr>
  );
}

export default function SkatersTab({ season, canWrite }: Props) {
  const qc = useQueryClient();
  const [levelFilter, setLevelFilter] = useState<FcLevel | "">("");
  const [includedOnly, setIncludedOnly] = useState(false);

  const { data: skaters = [], isLoading, error } = useQuery({
    queryKey: ["fc-skaters", season],
    queryFn: () => api.franceClubs.skaters(season),
  });

  const { data: rules } = useQuery({
    queryKey: ["fc-rules", season],
    queryFn: () => api.franceClubs.rules(season),
  });

  const update = useMutation({
    mutationFn: ({ id, data }: { id: number; data: FcSkaterUpdate }) =>
      api.franceClubs.updateSkater(season, id, data),
    onSettled: () => qc.invalidateQueries({ queryKey: ["fc-skaters", season] }),
  });

  if (isLoading) {
    return <p className="text-sm text-on-surface-variant">Chargement des patineurs…</p>;
  }
  if (error) {
    return <p className="text-sm text-error">Impossible de charger les patineurs : {String(error)}</p>;
  }

  const unlinked = skaters.filter((s) => !s.linked).length;
  const visible = skaters.filter(
    (s) => (!levelFilter || s.level === levelFilter) && (!includedOnly || s.included),
  );

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center gap-2 text-xs">
        <select
          value={levelFilter}
          onChange={(e) => setLevelFilter(e.target.value as FcLevel | "")}
          aria-label="Filtrer par niveau"
          className="bg-surface-container-high rounded-lg px-3 py-1.5 text-sm text-on-surface focus:outline-none focus:ring-2 focus:ring-primary"
        >
          <option value="">Tous les niveaux</option>
          {FC_LEVELS.map((l) => (
            <option key={l} value={l}>
              {levelLabel(l)}
            </option>
          ))}
        </select>
        <label className="flex items-center gap-1.5 text-on-surface">
          <input
            type="checkbox"
            checked={includedOnly}
            onChange={(e) => setIncludedOnly(e.target.checked)}
            className="rounded accent-primary"
          />
          Inclus seulement
        </label>
        {unlinked > 0 && (
          <span className="text-[10.5px] px-1.5 py-0.5 rounded bg-error-container text-error">
            {unlinked === 1
              ? "1 patineur non rapproché du French Ranking"
              : `${unlinked} patineurs non rapprochés du French Ranking`}
          </span>
        )}
        {!canWrite && <span className="text-on-surface-variant">Lecture seule</span>}
      </div>
      {update.isError && <p className="text-xs text-error">{String(update.error)}</p>}

      {skaters.length === 0 ? (
        <p className="text-sm text-on-surface-variant">
          Aucun patineur du club sur cette saison ou la précédente.
        </p>
      ) : (
        <div className="bg-surface-container-lowest rounded-2xl shadow-arctic overflow-x-auto">
          <table className="w-full text-xs">
            <thead>
              <tr className="bg-surface-container-low text-on-surface-variant text-left">
                <th className="font-semibold px-3 py-2">Inclus</th>
                <th className="font-semibold px-3 py-2">Patineur</th>
                <th className="font-semibold px-3 py-2">Cat. FC</th>
                <th className="font-semibold px-3 py-2">Niveau</th>
                <th className="font-semibold px-3 py-2">Divisions</th>
                <th className="font-semibold px-3 py-2">Score estimé (libre)</th>
              </tr>
            </thead>
            <tbody className="[&>tr:nth-child(even)]:bg-surface-container-low/40">
              {visible.map((s) => (
                <SkaterRow
                  key={s.skater_id}
                  s={s}
                  canWrite={canWrite}
                  r3InD1Allowed={!!rules?.allow_r3_in_d1}
                  onUpdate={(data) => update.mutateAsync({ id: s.skater_id, data })}
                />
              ))}
            </tbody>
          </table>
        </div>
      )}
      <p className="text-[11px] text-on-surface-variant">
        Le curseur se place sur le calcul automatique (repère gris, détail au survol). Déplacez-le pour
        ajuster ; ↺ revient au calcul. Bornes : de 0 à 1,5 × la meilleure référence des divisions possibles.
      </p>
    </div>
  );
}
