import { useEffect, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { api, type FcEntry, type FcScenarioPayload, type FcSubstitutes } from "../api/client";
import { useAuth } from "../auth/AuthContext";
import ClubTabBar from "../components/ClubTabBar";
import { useConfirmDialog } from "../components/ConfirmDialog";
import ReferencesTab from "../components/france-clubs/ReferencesTab";
import ScenariosTab from "../components/france-clubs/ScenariosTab";
import TeamTab from "../components/france-clubs/TeamTab";
import { parseScenarioLink, scenarioSearch, type OpenScenario } from "../components/france-clubs/scenarioLink";
import {
  applyScenario,
  UNSAVED_CONFIRM,
  UNSAVED_MESSAGE,
  UNSAVED_TITLE,
  type FcTab,
  type FcWorkspace,
} from "../components/france-clubs/workspace";
import { useLeaveGuard } from "../utils/leaveGuard";

const TABS: { id: FcTab; label: string }[] = [
  { id: "references", label: "Références" },
  { id: "team", label: "Équipe" },
  { id: "scenarios", label: "Scénarios" },
];

export default function FranceClubsPage() {
  const { user } = useAuth();
  const canWrite = user?.role === "admin" || user?.role === "coach";

  const { data: config } = useQuery({
    queryKey: ["config"],
    queryFn: api.config.get,
    staleTime: Infinity,
  });
  const { data: availableSeasons = [] } = useQuery({
    queryKey: ["competition-seasons"],
    queryFn: api.competitions.seasons,
  });

  // Lien partagé : ?saison=…&scenario=… (lu une fois à l'arrivée).
  const [searchParams, setSearchParams] = useSearchParams();
  const [link] = useState(() => parseScenarioLink(searchParams));
  const [linkError, setLinkError] = useState<string | null>(null);
  const linkHandled = useRef(false);

  const [selectedSeason, setSelectedSeason] = useState<string | null>(link.season);
  const season = selectedSeason ?? config?.current_season ?? null;
  const [tab, setTab] = useState<FcTab>("references");

  // Composition en cours, partagée entre Équipe et Scénarios.
  const [composition, setComposition] = useState<FcEntry[]>([]);
  const [scenario, setScenario] = useState<FcScenarioPayload | null>(null);
  const [dirty, setDirty] = useState(false);
  const [saved, setSaved] = useState<FcEntry[]>([]);
  const [proposals, setProposals] = useState<FcSubstitutes | null>(null);
  const [openScenario, setOpenScenario] = useState<OpenScenario | null>(null);

  useEffect(() => {
    if (!dirty) return;
    const handler = (e: BeforeUnloadEvent) => {
      e.preventDefault();
      e.returnValue = "";
    };
    window.addEventListener("beforeunload", handler);
    return () => window.removeEventListener("beforeunload", handler);
  }, [dirty]);

  // Ouverture du scénario désigné par le lien, une seule fois, puis nettoyage de l'URL.
  useEffect(() => {
    if (link.scenarioId == null || !season || linkHandled.current) return;
    linkHandled.current = true;
    api.franceClubs.scenarios
      .get(season, link.scenarioId)
      .then((sc) =>
        applyScenario(
          { setComposition, setSaved, setScenario, setProposals, setDirty, openTab: setTab, setOpenScenario },
          sc,
        ),
      )
      .catch(() => setLinkError("Scénario introuvable : il a peut-être été supprimé."));
  }, [season, link.scenarioId]);

  // L'adresse reflète le scénario ouvert (copiable telle quelle), sinon elle est nettoyée.
  useEffect(() => {
    if (!season) return;
    setSearchParams(scenarioSearch(season, openScenario), { replace: true });
  }, [season, openScenario, setSearchParams]);

  const { ask, dialog } = useConfirmDialog();
  const confirmUnsaved = () =>
    ask({ title: UNSAVED_TITLE, message: UNSAVED_MESSAGE, confirmLabel: UNSAVED_CONFIRM });
  // Liens (barre latérale, onglets Club…) et déconnexion : confirmation avant de quitter.
  useLeaveGuard(dirty, confirmUnsaved);

  // Changer de sous-onglet ne perd rien : la composition est conservée ici.
  const changeTab = (next: FcTab) => {
    if (next !== tab) setTab(next);
  };

  const changeSeason = async (next: string) => {
    if (next === season || (dirty && !(await confirmUnsaved()))) return;
    setSelectedSeason(next);
    setComposition([]);
    setScenario(null);
    setOpenScenario(null);
    setSaved([]);
    setProposals(null);
    setDirty(false);
  };

  const seasons = Array.from(
    new Set([...(config?.current_season ? [config.current_season] : []), ...availableSeasons]),
  ).sort((a, b) => b.localeCompare(a));

  const workspace: FcWorkspace | null = season
    ? {
        season,
        canWrite,
        composition,
        setComposition,
        scenario,
        setScenario,
        dirty,
        setDirty,
        saved,
        setSaved,
        proposals,
        setProposals,
        openScenario,
        setOpenScenario,
        openTab: setTab,
        confirmUnsaved,
      }
    : null;

  return (
    <div className="p-6 space-y-6 font-body">
      <ClubTabBar />
      <div>
        <h1 className="text-2xl font-extrabold font-headline text-on-surface">France Clubs</h1>
        <p className="text-sm text-on-surface-variant mt-1">
          Références, scores estimés, équipe idéale et scénarios pour les Championnats de France des Clubs
        </p>
      </div>

      <div className="flex flex-wrap items-center gap-3">
        <div className="flex flex-wrap gap-1.5">
          {TABS.map((t) => (
            <button
              key={t.id}
              type="button"
              onClick={() => changeTab(t.id)}
              className={`text-xs font-semibold px-3 py-1.5 rounded-full transition-colors ${
                tab === t.id
                  ? "bg-primary text-on-primary"
                  : "bg-surface-container-high text-on-surface-variant hover:text-on-surface"
              }`}
            >
              {t.label}
            </button>
          ))}
        </div>
        <label className="flex items-center gap-2 text-xs text-on-surface-variant">
          Saison
          <select
            className="bg-surface-container-high rounded-lg px-3 py-1.5 text-sm text-on-surface focus:outline-none focus:ring-2 focus:ring-primary"
            value={season ?? ""}
            onChange={(e) => changeSeason(e.target.value)}
          >
            {season === null && <option value="">—</option>}
            {seasons.map((s) => (
              <option key={s} value={s}>
                {s === config?.current_season ? `${s} (en cours)` : s}
              </option>
            ))}
          </select>
        </label>
      </div>

      {linkError && <p className="text-xs text-error">{linkError}</p>}
      {!config ? (
        <p className="text-sm text-on-surface-variant">Chargement…</p>
      ) : !workspace ? (
        <p className="text-sm text-on-surface-variant">
          Aucune saison en cours n'est configurée (Réglages › Club).
        </p>
      ) : tab === "references" ? (
        <ReferencesTab season={workspace.season} canWrite={canWrite} />
      ) : tab === "team" ? (
        <TeamTab workspace={workspace} />
      ) : (
        <ScenariosTab workspace={workspace} />
      )}
      {dialog}
    </div>
  );
}
