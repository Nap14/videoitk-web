# UI checklist: React 19, TypeScript 5.7, Vite 6, Tailwind 4

Sources: react.dev "Rules of React" (purity, rules of hooks), react.dev "You Might Not Need an Effect",
typescript-eslint recommended, WAI-ARIA Authoring Practices, eslint-plugin-jsx-a11y.
ESLint already enforces the mechanical part (`npm run lint`); look for what a linter cannot see.

## Correctness
- **Purity.** Components and hooks return the same output for the same props/state. No `Date.now()`,
  `Math.random()`, mutation of props/state or module variables during render. Do not mutate a value
  after it was passed to JSX.
- **Rules of hooks.** Top level only, before any early return; never in conditions, loops or callbacks.
- **Effects are for syncing with something outside React.** Flag an effect that only derives state from
  props/state (compute it during render or `useMemo`), that resets state on a prop change (use `key`),
  or that reacts to a user event (do it in the handler). `setState` in an effect body usually means one
  of these.
- **Effect dependencies** are complete; a disabled `exhaustive-deps` needs a comment saying why.
  Stale closures in intervals, timeouts and async handlers.
- **Async work** started in an effect is cancelled or ignored after unmount or when inputs change
  (`AbortController`, an `ignore` flag). No state update after unmount; no race where an older request
  overwrites a newer one.
- **Lists** have stable keys from data, not the index, when items can be reordered, added or removed.
- **Loading, empty and error states** exist for every request. Errors from `lib/api.ts` reach the user
  as readable Ukrainian text, not `[object Object]` or a raw status code.
- **Forms**: double submit is prevented (button disabled while saving), validation messages are shown
  next to the field, and the input keeps the user's value after an error.

## TypeScript
- No `any`, no `as` casts that hide a real mismatch, no non-null `!` on values that can be null.
  API shapes live in `lib/types.ts` and match the backend's Pydantic schemas (field names, nullability).
- Discriminated unions for status values instead of loose strings; exhaustive `switch` on them.

## Accessibility (the e2e tests rely on it)
- Every control has an accessible name: `<label htmlFor>`, `aria-label`, or visible text. Icon-only
  buttons (lucide icons) need `aria-label`.
- Clickable things are `<button>` or `<a href>`, not `div onClick`. Modals: focus moves into the dialog,
  Escape closes it, `role="dialog"` with `aria-modal` and a label.
- Colour is not the only carrier of meaning (status badges have text).

## Security in the browser
- No `dangerouslySetInnerHTML` with data that came from the API or the user.
- Links with `target="_blank"` to external sites carry `rel="noopener noreferrer"`.
- Tokens are not written to URLs, logs or `console` output. Bookmarklet code in `lmsBookmarklet.ts`
  must never embed a real token in preview mode.
- Preview mode (`lib/preview`) never calls write endpoints and never shows real data.

## Style and structure
- Tailwind utility classes, consistent with nearby components; no new CSS files for one-off styles.
- Components stay readable: a page file over ~400 lines that grows further should split out a component.
- User-facing text is Ukrainian, consistent with existing wording; no environment variable names.
- Time is displayed in the school timezone (Europe/Kyiv) via `lib/timezones.ts`, not via the browser's
  local zone, unless the UI explicitly shows the teacher's local time.
