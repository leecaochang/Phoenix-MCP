/**
 * Integration brand images, served by Home Assistant itself from `/api/brands/integration`.
 * The image URL carries the short-lived token Home Assistant hands its own frontend over the
 * websocket; without one (an older Home Assistant, or no connection) no image is asked for.
 */
import { currentHass } from "../api";

/** Home Assistant replaces the token every 30 minutes and still accepts the one before. */
const TOKEN_MS = 20 * 60 * 1000;

let cached: { token: string; at: number } | null = null;
let pending: Promise<string | null> | null = null;

/** The current brands token, or null when Home Assistant gives none. */
export function brandsToken(): Promise<string | null> {
  if (cached && Date.now() - cached.at < TOKEN_MS) return Promise.resolve(cached.token);
  if (pending) return pending;
  const hass = currentHass() as { callWS?: (msg: object) => Promise<{ token?: unknown }> } | null;
  if (!hass?.callWS) return Promise.resolve(null);
  pending = hass.callWS({ type: "brands/access_token" })
    .then((result) => {
      const token = typeof result?.token === "string" ? result.token : null;
      cached = token ? { token, at: Date.now() } : null;
      return token;
    })
    .catch(() => null)
    .finally(() => { pending = null; });
  return pending;
}

/** An integration's icon, the dark-background version in a dark theme; Home Assistant falls back to the plain one. */
export function brandIconUrl(domain: string, token: string, dark: boolean): string {
  return `/api/brands/integration/${encodeURIComponent(domain)}/${dark ? "dark_icon.png" : "icon.png"}?placeholder=no&token=${encodeURIComponent(token)}`;
}

/** Forget the token, for tests. */
export function resetBrandsToken(): void {
  cached = null;
  pending = null;
}
