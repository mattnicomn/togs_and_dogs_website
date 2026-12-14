// Network guard + mocked API for browser acceptance.
// Only the local dev server is reachable. /e2e-api/* is answered from the scenario's
// in-memory handlers; anything else is aborted and recorded so tests can prove that
// no request tried to leave the machine.

export const API_PREFIX = '/e2e-api';

const json = (status, body) => ({ status, body });

// Defaults the dashboards need on load. Scenarios override or extend these.
const defaultHandlers = () => ([
  { method: 'GET', path: /^\/admin\/tenant-info$/, respond: () => json(200, {
    company_id: 'tog_and_dogs', display_name: 'Togs & Dogs', status: 'active',
    calendar_provider: 'google', calendar_enabled: true,
  }) },
  { method: 'GET', path: /^\/admin\/auth\/status$/, respond: () => json(200, { status: 'CONNECTED' }) },
  { method: 'GET', path: /^\/admin\/staff$/, respond: () => json(200, { staff: [] }) },
  { method: 'GET', path: /^\/admin\/clients$/, respond: () => json(200, { clients: [] }) },
  { method: 'GET', path: /^\/admin\/requests$/, respond: () => json(200, { requests: [], lastKey: null }) },
  { method: 'GET', path: /^\/client\/requests$/, respond: () => json(200, { requests: [] }) },
  { method: 'GET', path: /^\/client\/pets$/, respond: () => json(200, { pets: [] }) },
  { method: 'POST', path: /^\/requests$/, respond: ({ body }) => (body?.action === 'staff-options'
    ? json(200, { staff_options: [] }) : json(200, { message: 'Request received.' })) },
]);

/**
 * Install the guard. `handlers` are tried before the defaults:
 *   { method, path: RegExp, respond: ({ path, query, body, calls }) => ({ status, body }) }
 * Returns { calls, blocked } for assertions.
 */
export async function installNetworkGuard(page, handlers = []) {
  const calls = [];
  const blocked = [];
  const all = [...handlers, ...defaultHandlers()];
  const appOrigin = `http://localhost:${process.env.E2E_PORT || 4317}`;

  await page.route('**/*', async (route) => {
    const request = route.request();
    const url = new URL(request.url());
    if (url.origin !== appOrigin) {
      blocked.push(request.url());
      return route.abort('blockedbyclient');
    }
    if (!url.pathname.startsWith(API_PREFIX)) {
      return route.continue();
    }
    const path = url.pathname.slice(API_PREFIX.length) || '/';
    let body = null;
    const raw = request.postData();
    if (raw) {
      try { body = JSON.parse(raw); } catch { body = raw; }
    }
    const call = { method: request.method(), path, query: url.searchParams.toString(), body,
      authorization: Boolean(request.headers()['authorization']) };
    calls.push(call);
    const handler = all.find(h => h.method === call.method && h.path.test(path));
    const result = handler ? await handler.respond({ ...call, url, calls }) : json(200, {});
    return route.fulfill({
      status: result.status ?? 200,
      contentType: 'application/json',
      body: JSON.stringify(result.body ?? {}),
    });
  });

  return { calls, blocked };
}

export const callsTo = (calls, method, pathRe) => calls.filter(c => c.method === method && pathRe.test(c.path));
