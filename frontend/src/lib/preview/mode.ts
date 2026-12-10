/**
 * Preview (demo) mode: opened from a "preview" invite link (`/?preview=<token>`), no account.
 *
 * Everything runs in the browser: once the link is checked, window.fetch is replaced (see fakeBackend)
 * so no request reaches the VideoITK API, Google or SendPulse, and nothing is stored anywhere.
 * The only real request is the link check itself; a revoked or expired link stops working on reload.
 */

const STORAGE_KEY = 'videoitk_preview_token';
export const PREVIEW_PARAM = 'preview';
/** Fired when the demo state changes outside React (e.g. the token state switcher) */
export const PREVIEW_CHANGED_EVENT = 'videoitk:preview-changed';

let active = false;

export function isPreviewMode(): boolean {
  return active;
}

export type PreviewStart = 'off' | 'on' | 'invalid';

/** Called once before the app renders. Reads the link from the URL or from this tab's session. */
export async function startPreviewIfRequested(): Promise<PreviewStart> {
  const url = new URL(window.location.href);
  const fromUrl = url.searchParams.get(PREVIEW_PARAM);
  if (fromUrl) {
    url.searchParams.delete(PREVIEW_PARAM);
    window.history.replaceState(null, '', url.pathname + url.search + url.hash);
  }
  const token = (fromUrl || sessionStorage.getItem(STORAGE_KEY) || '').trim();
  if (!token) return 'off';

  try {
    const res = await fetch(`/api/auth/invites/${encodeURIComponent(token)}`);
    const data = res.ok ? ((await res.json()) as { role?: string }) : null;
    if (!data || data.role !== 'preview') {
      sessionStorage.removeItem(STORAGE_KEY);
      return 'invalid';
    }
  } catch {
    sessionStorage.removeItem(STORAGE_KEY);
    return 'invalid';
  }

  sessionStorage.setItem(STORAGE_KEY, token); // a reload stays in the demo (its data starts over)
  const { installFakeBackend } = await import('./fakeBackend');
  installFakeBackend();
  active = true;
  return 'on';
}

/** Leaves the demo: forget the link for this tab and reload into the normal login page. */
export function exitPreview(): void {
  sessionStorage.removeItem(STORAGE_KEY);
  window.location.replace(window.location.pathname);
}
