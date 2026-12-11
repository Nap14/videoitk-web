# Security checklist (applies to every area)

Sources: OWASP API Security Top 10 (2023), OWASP ASVS 4 (auth, session, crypto chapters),
OWASP Cheat Sheets (JWT, OAuth2, File Upload, Secrets Management).
Report only issues this diff introduces or touches; this is a small app, so weigh real exposure
over theory.

## OWASP API Top 10 (2023), mapped to this app
1. **Broken object level authorization**: every id taken from the URL or body is checked against the
   current user (thumbnails, uploads, schedule slots, invites, calendar items). Signed links
   (`create_purpose_token`) are bound to one object and expire.
2. **Broken authentication**: JWT signature and expiry verified, secret not weak or default; password
   hashing with bcrypt; login and password-change endpoints do not reveal whether an email exists.
3. **Broken object property level authorization**: response models do not return fields the caller
   should not see; request models do not let a user set `role`, `user_id`, `school_id` or flags.
4. **Unrestricted resource consumption**: limits on upload size, list sizes, pagination, calls to paid
   APIs (Gemini) and on retries.
5. **Broken function level authorization**: admin and superadmin endpoints check the role server-side.
   Superadmin can never be granted through the API.
6. **Sensitive business flows**: invites cannot be reused or forged; preview mode cannot write.
7. **SSRF**: the server never fetches a URL taken from the user without an allow-list.
8. **Security misconfiguration**: CORS limited to the site's origin; debug off; error responses without
   stack traces; security headers kept.
9. **Inventory**: no forgotten debug or test endpoints left enabled in production.
10. **Unsafe consumption of APIs**: data from Google, YouTube, SendPulse, Gemini is validated before use
    and never trusted as HTML or as a path.

## OAuth (Google, YouTube)
- `state` is signed, bound to the user and short-lived; PKCE verifier kept server-side.
- Redirect targets after OAuth go through `safe_return_url` (no open redirect).
- Requested scopes are the minimum needed (`tests/test_google_oauth_scopes.py`).

## Secrets
- New secrets stored encrypted via `secret_store.py`; never logged, never returned to the browser
  (show a masked hint at most). OAuth client only from env (project-rules).
- Nothing secret or personal committed: grep the diff for tokens, keys, emails, phone numbers,
  real names, `.env` content. The repository is public.

## Browser side
- No token in URLs (it ends up in logs and history), no `dangerouslySetInnerHTML` with external data.
- Bookmarklets and `postMessage` handlers check the origin.

## Files
- Uploaded files: size and type checked, stored under a generated name, served with the right
  `Content-Type` and `nosniff`; no path built from user input (path traversal).
