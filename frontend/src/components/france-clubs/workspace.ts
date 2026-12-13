import type { FcEntry, FcScenarioPayload, FcSubstitutes } from "../../api/client";

export type FcTab = "references" | "team" | "scenarios";

/**
 * État de travail remonté dans `FranceClubsPage`, partagé entre les onglets
 * Équipe et Scénarios (composition en cours, perdue au rechargement).
 *
 * - `composition` : titulaires + remplaçants en cours d'édition.
 * - `scenario` : instantané du scénario ouvert (null sinon). L'onglet Équipe en
 *   déduit à chaque rendu, avec les réglages partagés COURANTS, les réglages à
 *   envoyer (`scenarioToSettings`), sans écrire les réglages partagés.
 * - `dirty` : modifications non enregistrées ; la page demande confirmation
 *   (fenêtre modale) avant de changer de saison ou de quitter la page par un lien
 *   ou la déconnexion, et pose un `beforeunload`.
 * - `saved` : composition de référence (dernier optimum, scénario ouvert ou
 *   enregistré) ; `dirty` = la composition en diffère (`isDirty`).
 * - `proposals` : dernière proposition de remplaçants (sous-titres « couvre … »).
 * - `openTab` : bascule de sous-onglet (ex. « Ouvrir » un scénario → Équipe),
 *   sans confirmation (l'appelant sait ce qu'il fait).
 */
export interface FcWorkspace {
  season: string;
  canWrite: boolean;
  composition: FcEntry[];
  setComposition: (c: FcEntry[]) => void;
  scenario: FcScenarioPayload | null;
  setScenario: (p: FcScenarioPayload | null) => void;
  dirty: boolean;
  setDirty: (d: boolean) => void;
  saved: FcEntry[];
  setSaved: (c: FcEntry[]) => void;
  proposals: FcSubstitutes | null;
  setProposals: (p: FcSubstitutes | null) => void;
  openTab: (tab: FcTab) => void;
  /** Fenêtre de confirmation « modifications non enregistrées » ; `true` = abandonner. */
  confirmUnsaved: () => Promise<boolean>;
}

export const UNSAVED_TITLE = "Modifications non enregistrées";
export const UNSAVED_MESSAGE =
  "La composition en cours n'est pas enregistrée. Abandonner les modifications ?";
export const UNSAVED_CONFIRM = "Abandonner les modifications";

/** Ouvre un scénario dans l'onglet Équipe (bouton « Ouvrir » ou lien partagé). */
export function applyScenario(
  w: Pick<FcWorkspace, "setComposition" | "setSaved" | "setScenario" | "setProposals" | "setDirty" | "openTab">,
  payload: FcScenarioPayload,
): void {
  const composition = payload.composition ?? [];
  w.setComposition(composition);
  w.setSaved(composition);
  // Les réglages à envoyer sont recalculés par l'onglet Équipe (réglages partagés courants).
  w.setScenario(payload);
  w.setProposals(null);
  w.setDirty(false);
  w.openTab("team");
}
