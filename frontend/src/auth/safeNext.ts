/** Cible de retour après connexion : chemin interne uniquement (pas de redirection ouverte). */
export function safeNext(next: string | null): string {
  if (!next || !next.startsWith("/") || next.startsWith("//") || next.startsWith("/\\")) return "/";
  return next;
}

/** Page de connexion qui ramène ensuite à la page demandée (lien partagé, par exemple). */
export function loginPath(pathname: string, search: string): string {
  const target = `${pathname}${search}`;
  return target === "/" ? "/login" : `/login?next=${encodeURIComponent(target)}`;
}
