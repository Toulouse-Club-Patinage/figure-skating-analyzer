/** Extrait le `detail` d'une erreur d'API (« 400 Bad Request: {"detail": …} »). */
export function apiErrorMessage(err: unknown): string {
  const text = String(err instanceof Error ? err.message : err);
  const match = text.match(/\{.*\}$/s);
  if (match) {
    try {
      const body = JSON.parse(match[0]);
      if (typeof body.detail === "string") return body.detail;
    } catch {
      /* message brut */
    }
  }
  return text;
}
