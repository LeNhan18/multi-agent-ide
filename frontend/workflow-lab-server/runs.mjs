// Read-only view of what the agents really did, for the agent network. The Python backend records it.
const json = (data, status = 200) => Response.json(data, { status, headers: { 'Cache-Control': 'no-store' } });

export function createRuns({ port = Number(process.env.AI_OFFICE_BACKEND_PORT || 8000), fetcher = fetch } = {}) {
  return async (url) => {
    const id = url.pathname.slice('/api/local/runs'.length).replace(/^\//, '');
    const after = url.searchParams.get('after') || '0';
    if ((id && !/^[0-9a-f]{32}$/.test(id)) || !/^\d{1,15}$/.test(after)) return json({ online: true }, 404);
    try {
      const response = await fetcher('http://127.0.0.1:' + port + '/api/chat/runs' + (id && '/' + id + '?after=' + after), {
        headers: { 'X-AI-Office': '1' }, redirect: 'error', signal: AbortSignal.timeout(5000),
      });
      if (!response.ok) return json({ online: true }, 404);
      const data = await response.json();
      return json(id ? { online: true, ...data } : { online: true, runs: data });
    } catch {
      return json({ online: false }, 503);
    }
  };
}
