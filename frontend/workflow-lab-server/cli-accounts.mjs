// Claude, GPT and Gemini through their official CLIs. The Python backend runs them; no token passes through here.
const providers = { claude: 'Claude Code', gpt: 'Codex', gemini: 'Antigravity' };
const json = (data, status = 200) => Response.json(data, { status, headers: { 'Cache-Control': 'no-store' } });

export function createCliAccounts(origin, { port = Number(process.env.AI_OFFICE_BACKEND_PORT || 8000), fetcher = fetch } = {}) {
  const call = (path, method = 'GET', { body, signal = AbortSignal.timeout(30000) } = {}) =>
    fetcher('http://127.0.0.1:' + port + '/api/chat/' + path, {
      method, signal, redirect: 'error',
      headers: { 'X-AI-Office': '1', ...(body && { 'Content-Type': 'application/json' }) },
      body: body && JSON.stringify(body),
    });
  return {
    async route(request, url) {
      const provider = url.pathname.slice('/api/local/cli/'.length);
      try {
        if (request.method === 'GET' && provider === 'accounts') {
          const response = await call('logins');
          return response.ok ? json({ online: true, accounts: await response.json() }) : json({ online: false, accounts: [] });
        }
        if (provider === 'update') {
          if (request.method === 'POST' && request.headers.get('Origin') !== origin) return json({ status: 'invalid' }, 403);
          const response = await call('update', request.method === 'POST' ? 'POST' : 'GET', { signal: AbortSignal.timeout(150000) });
          return json(response.status === 204 ? { status: 'ok' } : await response.json(), response.ok ? 200 : response.status);
        }
        const [id, action] = provider.split('/');
        if (request.method !== 'POST' || request.headers.get('Origin') !== origin) return json({ status: 'invalid' }, 403);
        if (!Object.hasOwn(providers, id) || !['sign-in', 'sign-out', 'install'].includes(action)) return json({ status: 'missing' }, 404);
        const response = await call('logins/' + id + (action === 'install' ? '/install' : ''), action === 'sign-out' ? 'DELETE' : 'POST');
        if (response.ok) return json({ status: 'ok' });
        const { detail } = await response.json();
        return json({ status: 'failed', detail: typeof detail === 'string' ? detail : '' }, 409);
      } catch {
        return request.method === 'GET' ? json({ online: false, accounts: [] }) : json({ status: 'offline' }, 503);
      }
    },
    async infer(id, { instructions, input, text }, signal) {
      const provider = id.slice('cli-'.length);
      try {
        const response = await call('complete', 'POST', {
          signal, body: { provider, instructions, prompt: input[0].content, json_schema: text.format.schema },
        });
        if (!response.ok) {
          return { error: { 401: 'account_missing', 429: 'limited' }[response.status] ?? 'unavailable' };
        }
        return { raw: (await response.json()).text, model: providers[provider] };
      } catch (error) {
        return { error: error.name === 'TimeoutError' ? 'timeout' : signal.aborted ? 'cancelled' : 'unavailable' };
      }
    },
  };
}
