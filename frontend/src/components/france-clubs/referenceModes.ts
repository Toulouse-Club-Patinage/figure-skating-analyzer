import type { FcReferenceCell, FcReferenceMode, FcReferenceModes } from "../../api/client";

export const FC_DIVISIONS = ["D1", "D2", "D3"] as const;

export interface ReferenceRow {
  key: string;
  cells: Partial<Record<string, FcReferenceCell>>;
}

/** Une ligne par catégorie (ordre d'apparition), une case par division. */
export function groupReferenceRows(cells: FcReferenceCell[]): ReferenceRow[] {
  const rows: ReferenceRow[] = [];
  const byKey = new Map<string, ReferenceRow>();
  for (const c of cells) {
    let row = byKey.get(c.key);
    if (!row) {
      row = { key: c.key, cells: {} };
      byKey.set(c.key, row);
      rows.push(row);
    }
    row.cells[c.division] = c;
  }
  return rows;
}

/** Bascule possible seulement s'il existe au moins un score cette saison. */
export function canToggle(cell: FcReferenceCell): boolean {
  return cell.auto_count > 0;
}

/** ⚠ : case en calcul auto, avec des scores mais trop peu pour un calcul fiable. */
export function showWarning(cell: FcReferenceCell): boolean {
  return cell.mode === "auto" && cell.auto_count > 0 && !cell.reliable;
}

export function warningText(count: number, threshold: number): string {
  const s = count > 1 ? "s" : "";
  return `Calcul peu fiable : seulement ${count} score${s} de libre dans cette catégorie (seuil : ${threshold}).`;
}

/** Cases affichées : les couples sont hors périmètre v1. */
export function visibleCells(cells: FcReferenceCell[]): FcReferenceCell[] {
  return cells.filter((c) => !c.key.startsWith("Couples"));
}

/*
 * Les bascules sont partagées entre entraîneurs et le serveur fusionne : on
 * n'envoie que les cases modifiées, jamais la carte complète (elle écraserait
 * les bascules posées entre-temps par quelqu'un d'autre).
 */

function changes(
  cells: FcReferenceCell[],
  pick: (c: FcReferenceCell) => FcReferenceMode | null,
): FcReferenceModes {
  const out: FcReferenceModes = {};
  for (const c of cells) {
    const mode = pick(c);
    if (mode) (out[c.key] ??= {})[c.division] = mode;
  }
  return out;
}

/** Une seule case. */
export function singleChange(key: string, division: string, mode: FcReferenceMode): FcReferenceModes {
  return { [key]: { [division]: mode } };
}

/** « Tout en auto (cases fiables) » : auto sur les seules cases fiables, les autres intactes. */
export function allAutoReliable(cells: FcReferenceCell[]): FcReferenceModes {
  return changes(cells, (c) => (canToggle(c) && c.reliable ? "auto" : null));
}

/** « Tout en CSNPA » : seulement les cases actuellement en auto. */
export function allCsnpa(cells: FcReferenceCell[]): FcReferenceModes {
  return changes(cells, (c) => (c.mode === "auto" ? "csnpa" : null));
}

export function isEmptyChange(modes: FcReferenceModes): boolean {
  return Object.keys(modes).length === 0;
}

/** 44.391 → "44,39" ; null → "—". */
export function formatScore(v: number | null | undefined): string {
  return v == null ? "—" : v.toFixed(2).replace(".", ",");
}
