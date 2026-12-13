import { useEffect, useState } from "react";
import { formatScore } from "./referenceModes";
import { clampScore, isAdjusted, markerPercent, scoreSource } from "./sliderBounds";

interface Props {
  autoScore: number | null;
  autoLabel: string;
  override: number | null;
  max: number;
  disabled?: boolean;
  /**
   * Valeur ajustée à enregistrer, ou null pour revenir au calcul automatique.
   * En cas d'échec (promesse rejetée), le curseur revient à la valeur enregistrée.
   */
  onCommit: (value: number | null) => Promise<unknown>;
}

/**
 * Curseur du score estimé : repère gris sur la valeur auto, déplacement = valeur
 * ajustée enregistrée au relâchement, ↺ = retour au calcul.
 */
export default function ScoreSlider({ autoScore, autoLabel, override, max, disabled, onCommit }: Props) {
  const committed = override ?? autoScore;
  const [value, setValue] = useState<number | null>(committed);
  const [touched, setTouched] = useState(false);

  useEffect(() => {
    setValue(committed);
    setTouched(false);
  }, [committed]);

  const save = (v: number | null) => {
    onCommit(v).catch(() => {
      setValue(committed);
      setTouched(false);
    });
  };

  const commit = () => {
    if (!touched || value == null) return;
    setTouched(false);
    const v = clampScore(value, max);
    if (v !== committed) save(v);
    else setValue(committed);
  };

  const adjusted = touched || isAdjusted(override);
  const source = touched ? "ajusté" : scoreSource(override, autoScore);

  return (
    <div className="flex items-center gap-2 w-full min-w-0">
      <div className="relative flex-1">
        {autoScore != null && (
          <div
            className="absolute -top-1 w-0.5 h-5 bg-outline pointer-events-none"
            style={{ left: `calc(${markerPercent(autoScore, max)}% - 1px)` }}
            title={autoLabel ? `Calcul auto : ${formatScore(autoScore)} (${autoLabel})` : `Calcul auto : ${formatScore(autoScore)}`}
          />
        )}
        <input
          type="range"
          min={0}
          max={max}
          step={0.1}
          value={value ?? 0}
          disabled={disabled}
          aria-label="Score estimé"
          onChange={(e) => {
            setValue(Number(e.target.value));
            setTouched(true);
          }}
          onPointerUp={commit}
          onKeyUp={commit}
          // Relâché hors du curseur : pas de pointerup sur l'input, on enregistre à la perte du focus.
          onBlur={commit}
          className="w-full accent-primary disabled:opacity-60"
        />
      </div>
      <span className={`font-mono font-semibold w-12 text-right ${adjusted ? "text-primary" : "text-on-surface"}`}>
        {formatScore(value)}
      </span>
      <span
        className={`text-[10.5px] w-16 ${adjusted ? "text-primary font-semibold" : "text-on-surface-variant"}`}
        title={source === "auto" ? autoLabel : undefined}
      >
        {source}
      </span>
      <button
        type="button"
        title="Revenir au calcul automatique"
        aria-label="Revenir au calcul automatique"
        disabled={disabled}
        onClick={() => save(null)}
        className={`w-6 h-6 rounded-md bg-primary-container/40 text-primary text-sm leading-6 ${
          isAdjusted(override) && autoScore != null && !disabled ? "visible" : "invisible"
        }`}
      >
        ↺
      </button>
    </div>
  );
}
