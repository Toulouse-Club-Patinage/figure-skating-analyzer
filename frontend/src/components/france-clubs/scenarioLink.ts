/** Lien partageable vers un scénario France Clubs (connexion et droits habituels requis). */
export const FC_PATH = "/club/france-clubs";

export function scenarioUrl(origin: string, season: string, id: number): string {
  const q = new URLSearchParams({ saison: season, scenario: String(id) });
  return `${origin}${FC_PATH}?${q.toString()}`;
}

export function parseScenarioLink(params: URLSearchParams): {
  season: string | null;
  scenarioId: number | null;
} {
  const s = params.get("saison");
  const id = params.get("scenario");
  return {
    season: s && /^\d{4}-\d{4}$/.test(s) ? s : null,
    scenarioId: id && /^\d+$/.test(id) ? Number(id) : null,
  };
}
