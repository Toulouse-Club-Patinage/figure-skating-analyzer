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

/** ⚠ : des scores existent mais trop peu pour un calcul fiable. */
export function showWarning(cell: FcReferenceCell): boolean {
  return cell.auto_count > 0 && !cell.reliable;
}

export function warningText(count: number, threshold: number): string {
  const s = count > 1 ? "s" : "";
  return `Calcul peu fiable : seulement ${count} score${s} de libre dans cette catégorie (seuil : ${threshold}).`;
}

function buildModes(
  cells: FcReferenceCell[],
  pick: (c: FcReferenceCell) => FcReferenceMode,
): FcReferenceModes {
  const out: FcReferenceModes = {};
  for (const c of cells) {
    (out[c.key] ??= {})[c.division] = pick(c);
  }
  return out;
}

/** Carte complète des modes actuellement appliqués. */
export function modesFromCells(cells: FcReferenceCell[]): FcReferenceModes {
  return buildModes(cells, (c) => c.mode);
}

/** Carte complète avec une seule case modifiée. */
export function withMode(
  cells: FcReferenceCell[],
  key: string,
  division: string,
  mode: FcReferenceMode,
): FcReferenceModes {
  return buildModes(cells, (c) => (c.key === key && c.division === division ? mode : c.mode));
}

/** « Tout en auto (cases fiables) » : auto là où le calcul est fiable, CSNPA ailleurs. */
export function allAutoReliable(cells: FcReferenceCell[]): FcReferenceModes {
  return buildModes(cells, (c) => (canToggle(c) && c.reliable ? "auto" : "csnpa"));
}

/** « Tout en CSNPA » : csnpa explicite partout (valable que le serveur fusionne ou remplace). */
export function allCsnpa(cells: FcReferenceCell[]): FcReferenceModes {
  return buildModes(cells, () => "csnpa");
}

/** 44.391 → "44,39" ; null → "—". */
export function formatScore(v: number | null | undefined): string {
  return v == null ? "—" : v.toFixed(2).replace(".", ",");
}
