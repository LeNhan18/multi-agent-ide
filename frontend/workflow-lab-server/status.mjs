// Read-only summary of the local Python backend for the start page. Titles and counts, never messages or memory.
export function createStatus({ port = Number(process.env.AI_OFFICE_BACKEND_PORT || 8000), fetcher = fetch } = {}) {
  const base = 'http://127.0.0.1:' + port;
  const get = async (path) => {
    const response = await fetcher(base + path, {
      headers: { 'X-AI-Office': '1' }, redirect: 'error', signal: AbortSignal.timeout(2500),
    });
    if (!response.ok) throw new Error('HTTP ' + response.status);
    return response.json();
  };
  return async () => {
    let online = false, chat = null;
    try { online = (await get('/health')).status === 'ok'; } catch {}
    if (online) {
      try {
        const [providers, sessions, memories, skills, home] = await Promise.all(
          ['providers', 'sessions', 'memories', 'skills', 'home'].map((name) => get('/api/chat/' + name)));
        chat = {
          providers: providers.map(({ id, installed }) => ({ id, installed })),
          sessions: sessions.length, memories: memories.length,
          skills: skills.filter((skill) => skill.enabled).length,
          recent: home.recent, usage: home.usage,
        };
      } catch {}
    }
    return Response.json({ online, chat, chatUrl: base + '/chat' }, { headers: { 'Cache-Control': 'no-store' } });
  };
}
