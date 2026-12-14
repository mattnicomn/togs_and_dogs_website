# Web browser acceptance (local, mocked)

Playwright + axe acceptance for the Togs & Dogs pilot web flows. **Local only**: not part of CI (no workflow change).

## Safety
- The app runs on a local Vite dev server with `VITE_API_URL=http://localhost:<port>/e2e-api` and dummy Cognito ids (`playwright.config.js`).
- `e2e/support/network.js` answers `/e2e-api/*` from in-memory fixtures and **aborts every request that is not to the local dev server**. Every test asserts that no request tried to leave the machine.
- Sessions are synthetic, unsigned test tokens written to `localStorage` (`e2e/support/session.js`). No real accounts, customer data, AWS, Cognito, Stripe or Google calls.
- Service workers are blocked so they cannot bypass the guard.

## Run
```
cd web
npm ci
npx playwright test                         # uses the installed Microsoft Edge
E2E_BROWSER_CHANNEL=chrome npx playwright test
E2E_OUTPUT_DIR=<dir> npx playwright test    # screenshots, a11y JSON, results.json
```
No browser download is needed when Edge or Chrome is installed (`E2E_BROWSER_CHANNEL` empty uses Playwright's bundled Chromium, which needs `npx playwright install chromium`).

## Coverage
Projects: `desktop` (1440x900) and `mobile` (390x844, touch).
- Public: homepage brand/content (no unverified claims or prices), services, `/portal` chooser, `/book` sign-in-first notice, 404, client Forgot password screen.
- Client: accept a sent quote (only `expected_revision` sent), 409 reload, load error + retry + empty state, signed-in `/book`.
- Owner: approval blocked for Meet & Greet → confirm → client-level verify (no `request_id`) → approve; quote block message without the prompt; dashboard load; "+ New Visit" hidden.
- Staff: Scheduler only, Start → Complete with notes on the exact visit, 403 for someone else's visit, no status panel.

Each screen gets a full-page screenshot (`<output>/screenshots/<project>/`) and an axe WCAG 2 A/AA scan (`<output>/a11y/<project>/`). **Critical** axe violations fail the test; serious and lower are recorded for the backlog.

These scenarios exercise the R2 web workflows (PR #99) and pilot brand/homepage changes together, with backend responses mocked to match the R1 approval gate (PR #98). On `main` alone the R2/brand assertions fail by design until those PRs merge.
