/**
 * "Токен → VideoITK" bookmarklet and the round trip VideoITK → SendPulse → VideoITK.
 *
 * 1. VideoITK opens SendPulse in a new tab (button, or the bookmark clicked on VideoITK itself).
 * 2. On SendPulse the teacher clicks the bookmark; it picks up the token (see bookmarkletSource) and
 *    posts it back to the VideoITK tab that opened it (postMessage, no reload, page state kept).
 *    VideoITK acknowledges; the SendPulse tab then closes itself.
 * 3. No opener / no acknowledgement (SendPulse opened by hand, or the browser cut the link between
 *    the tabs): a button opens VideoITK at `<origin>/#lms_token=<token>`, as before. The URL fragment
 *    is never sent to any server, and VideoITK removes it from the address bar immediately.
 */

export const LMS_TOKEN_HASH_KEY = 'lms_token';
/** postMessage types between the bookmarklet (on SendPulse) and VideoITK */
export const LMS_TOKEN_MESSAGE = 'videoitk-lms-token';
export const LMS_TOKEN_ACK = 'videoitk-lms-token-ack';
/** Fired by the bookmark when it is clicked on VideoITK itself: "open SendPulse for me" */
export const CONNECT_LMS_EVENT = 'videoitk:connect-lms';
/** window.name of the VideoITK tab, so a fallback window.open() lands in the same tab */
export const VIDEOITK_WINDOW_NAME = 'videoitk';
const SENDPULSE_WINDOW_NAME = 'videoitk-sendpulse';
const PENDING_STORAGE_KEY = 'videoitk_pending_lms_token';
const SENDPULSE_COOKIE_NAME = 'oauth_access_token';

/**
 * Plain JS executed on the SendPulse page. Kept readable here; it is URL-encoded into the bookmark.
 *
 * SendPulse keeps `oauth_access_token` as an HttpOnly cookie (unreadable from JS), but its own web
 * app sends the same token in the `Authorization: Bearer ...` header of every edu-service request.
 * So the bookmarklet temporarily wraps XMLHttpRequest/fetch, waits for the next such request
 * (the teacher just opens any course/lesson), and then offers a button that opens VideoITK.
 * The button click is a real user gesture, so the browser doesn't block the new tab.
 * DOM is built with createElement/textContent only (works under strict CSP / Trusted Types).
 */
function bookmarkletSource(videoitkOrigin: string): string {
  return `(() => {
  var target = ${JSON.stringify(videoitkOrigin)};
  if (location.origin === target) {
    /* clicked on VideoITK itself: it opens the school's SendPulse page */
    window.dispatchEvent(new CustomEvent('${CONNECT_LMS_EVENT}'));
    return;
  }
  if (!/(^|\\.)sendpulse\\.(com|ua)$/.test(location.hostname)) {
    alert('VideoITK: натисніть закладку на сторінці VideoITK (відкриється SendPulse) або на сторінці SendPulse.');
    return;
  }
  if (window.__videoitkLms) { return; }
  var isJwt = function (t) { return /^[A-Za-z0-9_-]+\\.[A-Za-z0-9_-]+\\.[A-Za-z0-9_-]+$/.test(t); };
  var done = false, timer = null;
  var oSet = XMLHttpRequest.prototype.setRequestHeader;
  var oFetch = window.fetch;

  var box = document.createElement('div');
  box.style.cssText = 'position:fixed;z-index:2147483647;right:16px;bottom:16px;max-width:340px;padding:14px 16px;border-radius:14px;background:#0f172a;color:#e2e8f0;font:13px/1.45 system-ui,sans-serif;box-shadow:0 10px 30px rgba(0,0,0,.45);border:1px solid #334155';
  var title = document.createElement('div');
  title.style.cssText = 'font-weight:700;margin-bottom:6px;color:#fbbf24';
  title.textContent = 'VideoITK';
  var text = document.createElement('div');
  var actions = document.createElement('div');
  actions.style.cssText = 'margin-top:10px;display:flex;gap:8px;justify-content:flex-end';
  var mkBtn = function (label, primary) {
    var b = document.createElement('button');
    b.type = 'button';
    b.textContent = label;
    b.style.cssText = 'cursor:pointer;border-radius:10px;padding:6px 12px;font:600 12px system-ui,sans-serif;border:1px solid ' + (primary ? '#6366f1;background:#4f46e5;color:#fff' : '#475569;background:transparent;color:#cbd5e1');
    return b;
  };
  var closeBtn = mkBtn('Закрити', false);
  box.appendChild(title); box.appendChild(text); box.appendChild(actions); actions.appendChild(closeBtn);
  document.body.appendChild(box);

  var restore = function () {
    XMLHttpRequest.prototype.setRequestHeader = oSet;
    window.fetch = oFetch;
    if (timer) clearTimeout(timer);
  };
  var cleanup = function () { restore(); box.remove(); delete window.__videoitkLms; };
  closeBtn.onclick = cleanup;
  window.__videoitkLms = true;

  var offerButton = function (tok) {
    text.textContent = 'Токен знайдено ✓ Натисніть, щоб передати його у VideoITK.';
    var go = mkBtn('Передати у VideoITK', true);
    go.onclick = function () {
      window.open(target + '/#${LMS_TOKEN_HASH_KEY}=' + encodeURIComponent(tok), '${VIDEOITK_WINDOW_NAME}');
      cleanup();
    };
    actions.appendChild(go);
    go.focus();
  };
  var found = function (tok) {
    if (done) return;
    done = true;
    restore();
    var opener = null;
    try { opener = window.opener; } catch (e) {}
    if (!opener) { offerButton(tok); return; }
    /* Back to the VideoITK tab that opened this one; it confirms with an ack */
    text.textContent = 'Токен знайдено ✓ Передаю у VideoITK…';
    var acked = false;
    var onAck = function (ev) {
      if (ev.origin !== target || !ev.data || ev.data.type !== '${LMS_TOKEN_ACK}') return;
      acked = true;
      window.removeEventListener('message', onAck);
      text.textContent = 'Токен передано у VideoITK ✓ Ця вкладка зараз закриється.';
      setTimeout(function () { cleanup(); window.close(); }, 1200);
    };
    window.addEventListener('message', onAck);
    try { opener.postMessage({ type: '${LMS_TOKEN_MESSAGE}', token: tok }, target); } catch (e) {}
    setTimeout(function () {
      if (acked) return;
      window.removeEventListener('message', onAck);
      offerButton(tok);
    }, 2500);
  };
  var check = function (v) {
    if (!v) return;
    var m = /^Bearer\\s+(\\S+)$/i.exec(String(v).trim());
    if (m && isJwt(m[1])) found(m[1]);
  };

  XMLHttpRequest.prototype.setRequestHeader = function (k, v) {
    try { if (String(k).toLowerCase() === 'authorization') check(v); } catch (e) {}
    return oSet.apply(this, arguments);
  };
  if (oFetch) {
    window.fetch = function (input, init) {
      try {
        var h = (init && init.headers) || (input && input.headers);
        if (h) {
          if (typeof Headers !== 'undefined' && h instanceof Headers) check(h.get('authorization'));
          else if (Array.isArray(h)) h.forEach(function (p) { if (String(p[0]).toLowerCase() === 'authorization') check(p[1]); });
          else for (var k in h) { if (k.toLowerCase() === 'authorization') check(h[k]); }
        }
      } catch (e) {}
      return oFetch.apply(this, arguments);
    };
  }

  /* If SendPulse ever stops marking the cookie HttpOnly, take it directly */
  var c = document.cookie.match(/(?:^|;\\s*)${SENDPULSE_COOKIE_NAME}=([^;]+)/);
  if (c) { var t = c[1]; try { t = decodeURIComponent(t); } catch (e) {} if (isJwt(t)) { found(t); return; } }

  text.textContent = 'Чекаю на токен… Відкрийте будь-який курс або урок у SendPulse (або перейдіть на іншу сторінку курсів).';
  timer = setTimeout(function () {
    if (done) return;
    restore();
    text.textContent = 'Не вдалося перехопити токен за 2 хв. Оновіть сторінку SendPulse, натисніть закладку і відкрийте курс.';
  }, 120000);
})();`;
}

/** Is this a SendPulse page (where the bookmarklet runs)? Used to trust incoming token messages. */
export function isSendPulseOrigin(origin: string): boolean {
  try {
    const u = new URL(origin);
    return u.protocol === 'https:' && /(^|\.)sendpulse\.(com|ua)$/i.test(u.hostname);
  } catch {
    return false;
  }
}

/**
 * Opens the school's SendPulse page in a new tab that keeps a link back to this one (no noopener),
 * so the bookmarklet there can hand the token straight back. Returns false if a popup blocker stopped it.
 */
export function openSendPulseForToken(url: string): boolean {
  window.name = VIDEOITK_WINDOW_NAME;
  const w = window.open(url, SENDPULSE_WINDOW_NAME);
  return Boolean(w);
}

/** Value for <a href>: percent-encoded so `#`, `%`, quotes etc. survive inside a bookmark URL. */
export function buildBookmarkletHref(videoitkOrigin: string = window.location.origin): string {
  const compact = bookmarkletSource(videoitkOrigin)
    .split('\n')
    .map((l) => l.trim())
    .join(' ');
  return `javascript:${encodeURIComponent(compact)}`;
}

/**
 * Reads `#lms_token=...` from the current URL and removes it from the address bar and the
 * history entry. Returns the token or null.
 */
export function consumeLmsTokenFromHash(): string | null {
  const hash = window.location.hash.replace(/^#/, '');
  if (!hash) return null;
  const params = new URLSearchParams(hash);
  const token = params.get(LMS_TOKEN_HASH_KEY);
  if (!token) return null;

  params.delete(LMS_TOKEN_HASH_KEY);
  const rest = params.toString();
  window.history.replaceState(
    null,
    '',
    window.location.pathname + window.location.search + (rest ? `#${rest}` : '')
  );
  return token.trim() || null;
}

/** Keeps the token for this tab only while the teacher logs in (sessionStorage, not localStorage). */
export function stashPendingLmsToken(token: string): void {
  sessionStorage.setItem(PENDING_STORAGE_KEY, token);
}

export function popPendingLmsToken(): string | null {
  const t = sessionStorage.getItem(PENDING_STORAGE_KEY);
  sessionStorage.removeItem(PENDING_STORAGE_KEY);
  return t;
}

export function clearPendingLmsToken(): void {
  sessionStorage.removeItem(PENDING_STORAGE_KEY);
}

/** Expiry of a JWT (without verifying it) — only for showing "дійсний до ..." to the teacher. */
export function jwtExpiry(token: string): Date | null {
  const parts = token.split('.');
  if (parts.length !== 3) return null;
  try {
    const json = atob(parts[1].replace(/-/g, '+').replace(/_/g, '/'));
    const exp = JSON.parse(json).exp;
    return typeof exp === 'number' ? new Date(exp * 1000) : null;
  } catch {
    return null;
  }
}

export function looksLikeJwt(token: string): boolean {
  return /^[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+$/.test(token);
}
