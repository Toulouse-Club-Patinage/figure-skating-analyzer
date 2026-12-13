import { useEffect, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api, type FcEntry, type FcSettingsOverride } from "../api/client";
import { useAuth } from "../auth/AuthContext";
import ClubTabBar from "../components/ClubTabBar";
import ReferencesTab from "../components/france-clubs/ReferencesTab";
import SkatersTab from "../components/france-clubs/SkatersTab";
import { UNSAVED_MESSAGE, type FcTab, type FcWorkspace } from "../components/france-clubs/workspace";

const TABS: { id: FcTab; label: string }[] = [
  { id: "references", label: "Références" },
  { id: "skaters", label: "Patineurs" },
  { id: "team", label: "Équipe" },
  { id: "scenarios", label: "Scénarios" },
];

/** Onglets Équipe et Scénarios : livrés par un autre lot (tâches 14 et 15). */
function ComingSoon({ workspace }: { workspace: FcWorkspace }) {
  return (
    <div
      className="bg-surface-container-low rounded-2xl p-8 text-center text-sm text-on-surface-variant"
      data-composition-size={workspace.composition.length}
    >
      Bientôt disponible
    </div>
  );
}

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

  const [selectedSeason, setSelectedSeason] = useState<string | null>(null);
  const season = selectedSeason ?? config?.current_season ?? null;
  const [tab, setTab] = useState<FcTab>("references");

  // Composition en cours, partagée entre Équipe et Scénarios.
  const [composition, setComposition] = useState<FcEntry[]>([]);
  const [settings, setSettings] = useState<FcSettingsOverride>({});
  const [dirty, setDirty] = useState(false);

  useEffect(() => {
    if (!dirty) return;
    const handler = (e: BeforeUnloadEvent) => {
      e.preventDefault();
      e.returnValue = "";
    };
    window.addEventListener("beforeunload", handler);
    return () => window.removeEventListener("beforeunload", handler);
  }, [dirty]);

  const confirmLeave = () => !dirty || window.confirm(UNSAVED_MESSAGE);

  const changeTab = (next: FcTab) => {
    if (next === tab || !confirmLeave()) return;
    setTab(next);
  };

  const changeSeason = (next: string) => {
    if (next === season || !confirmLeave()) return;
    setSelectedSeason(next);
    setComposition([]);
    setSettings({});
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
        settings,
        setSettings,
        dirty,
        setDirty,
        openTab: setTab,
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

      {!config ? (
        <p className="text-sm text-on-surface-variant">Chargement…</p>
      ) : !workspace ? (
        <p className="text-sm text-on-surface-variant">
          Aucune saison en cours n'est configurée (Réglages › Club).
        </p>
      ) : tab === "references" ? (
        <ReferencesTab season={workspace.season} canWrite={canWrite} />
      ) : tab === "skaters" ? (
        <SkatersTab season={workspace.season} canWrite={canWrite} />
      ) : (
        <ComingSoon workspace={workspace} />
      )}
    </div>
  );
}
