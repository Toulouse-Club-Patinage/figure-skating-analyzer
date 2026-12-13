import type { FcEntry, FcSettingsOverride, FcSubstitutes } from "../../api/client";

export type FcTab = "references" | "skaters" | "team" | "scenarios";

/**
 * État de travail remonté dans `FranceClubsPage`, partagé entre les onglets
 * Équipe et Scénarios (composition en cours, perdue au rechargement).
 *
 * - `composition` : titulaires + remplaçants en cours d'édition.
 * - `settings` : réglages appliqués à cette composition sans écrire les réglages
 *   partagés (renseignés quand on ouvre un scénario).
 * - `dirty` : modifications non enregistrées ; la page demande confirmation avant
 *   de changer de sous-onglet ou de saison et pose un `beforeunload`.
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
  settings: FcSettingsOverride;
  setSettings: (s: FcSettingsOverride) => void;
  dirty: boolean;
  setDirty: (d: boolean) => void;
  saved: FcEntry[];
  setSaved: (c: FcEntry[]) => void;
  proposals: FcSubstitutes | null;
  setProposals: (p: FcSubstitutes | null) => void;
  openTab: (tab: FcTab) => void;
}

export const UNSAVED_MESSAGE =
  "La composition en cours n'est pas enregistrée. Abandonner les modifications ?";
