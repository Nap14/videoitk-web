# E2E checklist: Playwright Test

Sources: playwright.dev "Best Practices", "Locators", "Test assertions", "Fixtures";
eslint-plugin-playwright recommended. **The project's own rules are in `e2e/README.md`: read it first,
it wins over anything here.** ESLint (`npm run lint` in `e2e/`) already enforces no `waitForTimeout`,
no `test.only`, awaited assertions and web-first assertions.

## Structure (from e2e/README.md)
- Locators and actions only in Page Objects (`e2e/pages/`); no `expect` there, except `waitUntilLoaded()`.
- Specs reach pages only through `App` (`app.upload`, `app.goToHistory()`), never `new XPage(page)`.
- A fragment that repeats is a component in `pages/components/`.
- Methods are named by intent (`startUpload`), not mechanics (`clickPlayButton`).
- Specs import `test`/`expect` from `e2e/fixtures`, not from `@playwright/test`.
- Data setup through the API controllers (`teacher.api.<controller>`), not through the UI, unless the
  UI flow itself is under test. One controller per backend service, extending `BaseController`.

## Locators
- Priority: `getByRole` with name → `getByLabel` → `getByText` → `getByTestId` last. No CSS or XPath
  in specs. If an element has no accessible name, the fix is in the app (`aria-label`, `<label>`).
- Locators are strict: they match one element. `.first()`/`.nth()` need a reason.

## Isolation and stability
- Each test creates its own teacher (fixture) and its own data; no shared state, no order dependency.
  The suite runs `fullyParallel` with `retries: 0`.
- External services are mocked (YouTube via the `youtube` fixture); tests never reach Google, YouTube,
  SendPulse or the production site.
- Waiting is done by web-first assertions (`await expect(locator).toBeVisible()`), never by sleeps or by
  polling `isVisible()`.
- Dates: tests run with the configured `timezoneId`; time-dependent tests fix the clock
  (`page.clock`) instead of depending on today's date.

## Coverage
- The spec covers the user-visible behaviour the branch changed, including the error path where it
  matters (failed upload, invalid input).
- A regression spec fails without the fix. If unsure, ask the author how this was checked.
- Assertions check what the user sees (text, state of controls), not implementation details.

## Hygiene
- Credentials only from `e2e/.env` via `config/env.ts`; nothing hardcoded, not even test passwords.
- No real names or emails: use `fixtures/factories.ts`.
- Tags (`@smoke`) consistent with existing specs.
