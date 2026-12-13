import { useEffect, useRef } from "react";

/** Ce qu'il faut savoir d'un clic pour décider s'il quitte la page. */
export interface GuardedClick {
  button: number;
  /** Ctrl, Cmd, Maj ou Alt enfoncé (ouverture dans un autre onglet…). */
  modifier: boolean;
  defaultPrevented: boolean;
  /** `link` : un `<a href>` ; `button` : un élément marqué `data-leave-guard`. */
  kind: "link" | "button";
  /** URL absolue du lien (null pour un bouton ou un lien sans href). */
  href: string | null;
  target: string | null;
  download: boolean;
  origin: string;
  currentPath: string;
}

/**
 * Vrai si le clic ferait quitter la page courante dans le même onglet : lien
 * interne vers une autre page, ou bouton marqué `data-leave-guard` (déconnexion).
 */
export function shouldGuardClick(c: GuardedClick): boolean {
  if (c.defaultPrevented || c.button !== 0 || c.modifier) return false;
  if (c.kind === "button") return true;
  if (!c.href || c.download || (c.target && c.target !== "_self")) return false;
  const url = new URL(c.href);
  if (url.origin !== c.origin) return false;
  return url.pathname !== c.currentPath || url.search !== "";
}

/**
 * Tant que `active` est vrai, intercepte (en phase de capture, avant React Router)
 * les clics qui quitteraient la page et demande confirmation via `confirm`.
 * Si l'utilisateur confirme, le clic est rejoué tel quel.
 * Le bouton Précédent du navigateur n'est pas couvert (popstate n'est pas annulable).
 */
export function useLeaveGuard(active: boolean, confirm: () => Promise<boolean>): void {
  const confirmRef = useRef(confirm);
  confirmRef.current = confirm;

  useEffect(() => {
    if (!active) return;
    let bypass = false;
    const handler = (e: MouseEvent) => {
      if (bypass) return;
      const start = e.target instanceof Element ? e.target : null;
      const el = start?.closest<HTMLElement>("a[href], [data-leave-guard]");
      if (!el) return;
      const isLink = el instanceof HTMLAnchorElement && !el.hasAttribute("data-leave-guard");
      const guarded = shouldGuardClick({
        button: e.button,
        modifier: e.metaKey || e.ctrlKey || e.shiftKey || e.altKey,
        defaultPrevented: e.defaultPrevented,
        kind: isLink ? "link" : "button",
        href: isLink ? (el as HTMLAnchorElement).href || null : null,
        target: el.getAttribute("target"),
        download: el.hasAttribute("download"),
        origin: window.location.origin,
        currentPath: window.location.pathname,
      });
      if (!guarded) return;
      e.preventDefault();
      e.stopPropagation();
      void confirmRef.current().then((ok) => {
        if (!ok) return;
        bypass = true;
        try {
          el.click();
        } finally {
          bypass = false;
        }
      });
    };
    document.addEventListener("click", handler, true);
    return () => document.removeEventListener("click", handler, true);
  }, [active]);
}
