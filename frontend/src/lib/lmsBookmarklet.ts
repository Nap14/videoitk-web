/**
 * "Передати токен у VideoITK" bookmarklet.
 *
 * The teacher clicks the bookmark while on SendPulse. The script picks up the SendPulse token
 * (see bookmarkletSource) and opens VideoITK at `<origin>/#lms_token=<token>`. The URL fragment (after #) is never
 * sent to any server, and VideoITK removes it from the address bar immediately after reading it.
 */

export const LMS_TOKEN_HASH_KEY = 'lms_token';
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
  if (!/(^|\\.)sendpulse\\.(com|ua)$/.test(location.hostname)) {
    alert('VideoITK: спершу відкрийте SendPulse (login.sendpulse.com) і натисніть закладку там.');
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

  var found = function (tok) {
    if (done) return;
    done = true;
    restore();
    text.textContent = 'Токен знайдено ✓ Натисніть, щоб передати його у VideoITK.';
    var go = mkBtn('Передати у VideoITK', true);
    go.onclick = function () {
      window.open(target + '/#${LMS_TOKEN_HASH_KEY}=' + encodeURIComponent(tok), 'videoitk');
      cleanup();
    };
    actions.appendChild(go);
    go.focus();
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
