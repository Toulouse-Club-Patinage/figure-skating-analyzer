import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, type FcReferenceCell, type FcReferenceModes } from "../../api/client";
import {
  FC_DIVISIONS,
  allAutoReliable,
  allCsnpa,
  canToggle,
  formatScore,
  groupReferenceRows,
  isEmptyChange,
  showWarning,
  singleChange,
  visibleCells,
  warningText,
} from "./referenceModes";
import SeasonRulesPanel from "./SeasonRulesPanel";

interface Props {
  season: string;
  canWrite: boolean;
}

function Toggle({
  on,
  disabled,
  title,
  onClick,
}: {
  on: boolean;
  disabled: boolean;
  title: string;
  onClick: () => void;
}) {
  return (
    <button
      type="button"
      role="switch"
      aria-checked={on}
      aria-label={title}
      title={title}
      disabled={disabled}
      onClick={onClick}
      className={`relative w-7 h-4 rounded-full shrink-0 transition-colors ${
        on ? "bg-primary" : "bg-outline-variant"
      } ${disabled ? "opacity-35 cursor-not-allowed" : "cursor-pointer"}`}
    >
      <span
        className={`absolute top-0.5 w-3 h-3 rounded-full bg-white transition-all ${
          on ? "left-3.5" : "left-0.5"
        }`}
      />
    </button>
  );
}

function ReferenceCellView({
  cell,
  threshold,
  canWrite,
  busy,
  onToggle,
}: {
  cell: FcReferenceCell | undefined;
  threshold: number;
  canWrite: boolean;
  busy: boolean;
  onToggle: (cell: FcReferenceCell) => void;
}) {
  if (!cell) {
    return <div className="text-right text-on-surface-variant">—</div>;
  }
  const auto = cell.mode === "auto";
  const toggleable = canToggle(cell);
  const toggleTitle = !toggleable
    ? "Aucun score cette saison : calcul impossible"
    : auto
      ? `Revenir à la référence CSNPA (${formatScore(cell.csnpa)})`
      : `Basculer sur le calcul auto (${formatScore(cell.auto_mean)}, ${cell.auto_count} score${cell.auto_count > 1 ? "s" : ""})`;
  return (
    <div className="flex items-center justify-end gap-2">
      <span
        className="w-4 text-center cursor-help"
        title={showWarning(cell) ? warningText(cell.auto_count, threshold) : undefined}
      >
        {showWarning(cell) ? "⚠️" : ""}
      </span>
      <span className={`font-mono font-semibold w-14 text-right ${auto ? "text-primary" : "text-on-surface"}`}>
        {formatScore(cell.effective)}
      </span>
      <span className={`text-[10px] w-16 ${auto ? "text-primary" : "text-on-surface-variant"}`}>
        {auto ? `auto · n=${cell.auto_count}` : "CSNPA"}
      </span>
      <Toggle
        on={auto}
        disabled={!canWrite || !toggleable || busy}
        title={toggleTitle}
        onClick={() => onToggle(cell)}
      />
    </div>
  );
}

function ReferencesTable({ season, canWrite }: Props) {
  const qc = useQueryClient();
  const { data, isLoading, error } = useQuery({
    queryKey: ["fc-references", season],
    queryFn: () => api.franceClubs.references(season),
  });

  const save = useMutation({
    mutationFn: (changes: FcReferenceModes) => api.franceClubs.setReferenceModes(season, changes),
    onSuccess: (fresh) => qc.setQueryData(["fc-references", season], fresh),
    // Les bornes des curseurs dépendent des références effectives.
    onSettled: () => qc.invalidateQueries({ queryKey: ["fc-skaters", season] }),
  });
  const send = (changes: FcReferenceModes) => {
    if (!isEmptyChange(changes)) save.mutate(changes);
  };

  if (isLoading) {
    return <p className="text-sm text-on-surface-variant">Chargement des références…</p>;
  }
  if (error || !data) {
    return <p className="text-sm text-error">Impossible de charger les références : {String(error)}</p>;
  }

  const cells = visibleCells(data.cells);
  const rows = groupReferenceRows(cells);
  const busy = save.isPending;

  return (
    <div className="space-y-3">
      <p className="text-xs text-on-surface-variant">
        Par défaut, chaque case reprend la référence publiée par la CSNPA. La bascule la remplace
        par la moyenne du programme libre calculée sur la saison.
      </p>

      {canWrite && (
        <div className="flex flex-wrap gap-2">
          <button
            type="button"
            disabled={busy || isEmptyChange(allAutoReliable(cells))}
            onClick={() => send(allAutoReliable(cells))}
            className="px-3 py-1.5 bg-surface-container-high text-on-surface rounded-lg text-xs font-semibold hover:bg-surface-container-highest transition-colors disabled:opacity-50"
          >
            Tout en auto (cases fiables)
          </button>
          <button
            type="button"
            disabled={busy || isEmptyChange(allCsnpa(cells))}
            onClick={() => send(allCsnpa(cells))}
            className="px-3 py-1.5 bg-surface-container-high text-on-surface rounded-lg text-xs font-semibold hover:bg-surface-container-highest transition-colors disabled:opacity-50"
          >
            Tout en CSNPA
          </button>
        </div>
      )}
      {save.isError && <p className="text-xs text-error">{String(save.error)}</p>}

      <div className="bg-surface-container-lowest rounded-2xl shadow-arctic overflow-x-auto">
        <table className="w-full text-xs">
          <thead>
            <tr className="bg-surface-container-low text-on-surface-variant">
              <th className="text-left font-semibold px-3 py-2">Catégorie</th>
              {FC_DIVISIONS.map((d) => (
                <th key={d} className="text-right font-semibold px-3 py-2">
                  {d}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.map((row, i) => (
              <tr key={row.key} className={i % 2 ? "bg-surface-container-low/40" : ""}>
                <td className="px-3 py-2 text-on-surface whitespace-nowrap">{row.key}</td>
                {FC_DIVISIONS.map((d) => (
                  <td key={d} className="px-3 py-2">
                    <ReferenceCellView
                      cell={row.cells[d]}
                      threshold={data.threshold}
                      canWrite={canWrite}
                      busy={busy}
                      onToggle={(c) =>
                        send(singleChange(c.key, c.division, c.mode === "auto" ? "csnpa" : "auto"))
                      }
                    />
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <div className="flex flex-wrap gap-4 text-[11px] text-on-surface-variant">
        <span>■ gris : référence publiée par la CSNPA</span>
        <span className="text-primary">■ bleu : calcul auto de la saison</span>
        <span>⚠ calcul auto sur moins de {data.threshold} scores</span>
        {!canWrite && <span>Lecture seule</span>}
      </div>
    </div>
  );
}

export default function ReferencesTab({ season, canWrite }: Props) {
  return (
    <div className="space-y-4">
      <SeasonRulesPanel season={season} canWrite={canWrite} />
      <ReferencesTable season={season} canWrite={canWrite} />
    </div>
  );
}
