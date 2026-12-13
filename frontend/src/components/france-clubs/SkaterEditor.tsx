import { useState } from "react";
import type { FcGender, FcLevel, FcSkater, FcSkaterUpdate } from "../../api/client";
import ScoreSlider from "./ScoreSlider";
import { FC_AGES, FC_LEVELS, levelLabel } from "./sliderBounds";

const selectCls =
  "bg-surface-container-lowest rounded-md px-1.5 py-1 text-xs text-on-surface focus:outline-none focus:ring-2 focus:ring-primary disabled:opacity-60";

interface Props {
  skater: FcSkater;
  canWrite: boolean;
  /** Scénario ouvert : ses scores ajustés s'appliquent, le curseur partagé est inactif. */
  scenarioOpen: boolean;
  /** Enregistre un réglage partagé du patineur ; rejet = valeurs du serveur réaffichées. */
  onUpdate: (data: FcSkaterUpdate) => Promise<unknown>;
}

/**
 * Réglages partagés d'un patineur, dans la mini-carte de l'onglet Équipe :
 * curseur du score de référence, puis (crayon) catégorie d'âge, sexe et niveau.
 */
export default function SkaterEditor({ skater: s, canWrite, scenarioOpen, onUpdate }: Props) {
  const [editing, setEditing] = useState(false);
  const set = (data: FcSkaterUpdate) => {
    onUpdate(data).catch(() => undefined);
  };
  const ov = s.overrides ?? {};
  const ageOverride = ov.age_category_override ?? null;
  const genderOverride = ov.gender_override ?? null;
  const levelOverride = ov.level_override ?? null;

  return (
    <div className="space-y-2">
      <div className="flex items-center gap-2">
        <span className="text-on-surface-variant whitespace-nowrap">Score de référence</span>
        <button
          type="button"
          onClick={() => setEditing((v) => !v)}
          aria-expanded={editing}
          aria-label={`Modifier la fiche de ${s.name}`}
          title="Catégorie, sexe, niveau"
          className={`ml-auto w-6 h-6 rounded-md flex items-center justify-center text-on-surface-variant hover:text-on-surface hover:bg-surface-container ${
            editing ? "bg-surface-container text-on-surface" : ""
          }`}
        >
          <span className="material-symbols-outlined text-base">edit</span>
        </button>
      </div>
      <ScoreSlider
        autoScore={s.auto_score}
        autoLabel={s.auto_label}
        override={s.score_override}
        max={s.slider_max}
        disabled={!canWrite || scenarioOpen}
        onCommit={(v) => onUpdate({ score_override: v })}
      />
      {scenarioOpen && (
        <p className="text-[10.5px] text-on-surface-variant">
          Scénario ouvert : ses propres scores s'appliquent. Revenez aux réglages partagés pour ajuster ce curseur.
        </p>
      )}
      {editing && (
        <div className="flex flex-wrap items-center gap-2">
          <select
            value={ageOverride ?? ""}
            disabled={!canWrite}
            aria-label="Catégorie France Clubs"
            onChange={(e) => set({ age_category_override: e.target.value || null })}
            className={`${selectCls} ${s.age_category == null ? "bg-error-container text-error" : ""}`}
          >
            <option value="">
              {s.age_category == null ? "Catégorie ? à saisir" : ageOverride ? "Auto" : `Auto · ${s.age_category}`}
            </option>
            {FC_AGES.map((a) => (
              <option key={a} value={a}>
                {a}
              </option>
            ))}
          </select>
          <select
            value={genderOverride ?? ""}
            disabled={!canWrite}
            aria-label="Sexe"
            onChange={(e) => set({ gender_override: (e.target.value || null) as FcGender | null })}
            className={`${selectCls} ${s.gender == null ? "bg-error-container text-error" : ""}`}
          >
            <option value="">
              {s.gender == null ? "Sexe ? à saisir" : genderOverride ? "Auto" : `Auto · ${s.gender}`}
            </option>
            <option value="F">F</option>
            <option value="H">H</option>
          </select>
          <select
            value={levelOverride ?? ""}
            disabled={!canWrite}
            aria-label="Niveau"
            title={s.filiere ? `Filière French Ranking : ${s.filiere}` : undefined}
            onChange={(e) => set({ level_override: (e.target.value || null) as FcLevel | null })}
            className={`${selectCls} ${s.level == null ? "bg-error-container text-error" : ""}`}
          >
            <option value="">
              {s.level == null ? "Niveau ? à saisir" : levelOverride ? "Auto" : `Auto · ${levelLabel(s.level)}`}
            </option>
            {FC_LEVELS.map((l) => (
              <option key={l} value={l}>
                {levelLabel(l)}
              </option>
            ))}
          </select>
        </div>
      )}
    </div>
  );
}
